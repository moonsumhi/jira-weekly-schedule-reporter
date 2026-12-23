"""Personal and explicitly shared documents in the shared drive."""

import asyncio
import hashlib
import json
import logging
import os
import re
from copy import deepcopy
from datetime import datetime, timezone
from html import unescape
from io import BytesIO
from pathlib import Path
from shutil import copyfile, rmtree
from uuid import uuid4
from typing import Literal
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from bson import BSON, ObjectId
from bson import json_util
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.db.mongo import MongoClientManager
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.utils.board_document_types import BOARD_DOCUMENT_TYPE_DEFAULTS
from app.utils.mongo import oid as parse_oid

router = APIRouter()
MAX_DRIVE_TAGS = 50
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
ARCHIVE_EXTENSIONS = {".zip", ".7z", ".rar", ".tar", ".gz", ".tgz"}
ARCHIVE_STORAGE = Path(os.getenv("DRIVE_ARCHIVE_DIR", "/app/uploads/drive-archives"))
VERSION_STORAGE = Path(os.getenv("DRIVE_VERSION_DIR", "/app/uploads/drive-versions"))
VERSIONED_KINDS = {"post", "mindmap", "diagram", "spreadsheet", "excel", "archive"}


def _archive_path(document_id: str) -> Path:
    parse_oid(document_id, "잘못된 문서 ID입니다.")
    return ARCHIVE_STORAGE / document_id


class DriveDocumentInput(BaseModel):
    kind: Literal["post", "mindmap", "diagram", "spreadsheet", "excel", "archive"]
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=200000)
    doc_type: str = Field(default="none", max_length=80)
    is_shared: bool = False
    editor_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list, max_length=MAX_DRIVE_TAGS)
    parent_id: str | None = None
    folder_id: str | None = None
    expected_version: int | None = None


class DriveFolderInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    parent_id: str | None = None
    is_shared: bool = False
    editor_ids: list[str] = Field(default_factory=list)


class DriveFolderRenameInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class DriveFolderMoveInput(BaseModel):
    parent_id: str | None


class DriveDocumentMoveInput(BaseModel):
    folder_id: str | None = None
    expected_version: int


class DrivePostPresetInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    title: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=100000)
    tags: list[str] = Field(default_factory=list, max_length=MAX_DRIVE_TAGS)
    doc_type: str = Field(default="none", max_length=80)


def _collection():
    return MongoClientManager.get_db()["drive_documents"]


def _folder_collection():
    return MongoClientManager.get_db()["drive_folders"]


def _history_collection():
    return MongoClientManager.get_db()["drive_document_history"]


def _version_collection():
    return MongoClientManager.get_db()["drive_document_versions"]


def _version_path(document_id: str, version_number: int) -> Path:
    parse_oid(document_id, "Invalid document ID.")
    if version_number < 1:
        raise ValueError("Version numbers start at one.")
    return VERSION_STORAGE / document_id / f"v{version_number}.zip"


async def remove_drive_document_versions(document_id: str) -> None:
    await _version_collection().delete_many({"document_id": document_id})
    await asyncio.to_thread(rmtree, VERSION_STORAGE / document_id, True)


def _write_version_archive(
    path: Path,
    document: dict,
    sheets: list[dict],
    images: list[dict],
    excel_bytes: bytes | None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("document.json", json_util.dumps(document))
            for index, sheet in enumerate(sheets):
                archive.writestr(f"sheets/{index}.json", json_util.dumps(sheet))
            for index, image in enumerate(images):
                archive.writestr(f"images/{index}.json", json_util.dumps(image))
            if excel_bytes is not None:
                archive.writestr("workbook.xlsx", excel_bytes)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


async def capture_drive_document_version(
    document_id: str,
    *,
    actor_id: str | None,
    actor_name: str,
) -> dict | None:
    """Persist an adoptable snapshot for the current editable document state."""
    document_oid = parse_oid(document_id, "Invalid document ID.")
    documents = _collection()
    existing = await documents.find_one({"_id": document_oid, "is_deleted": {"$ne": True}})
    if not existing or existing.get("kind") not in VERSIONED_KINDS:
        return None
    if existing.get("kind") == "excel":
        from app.routers.drive_excel import _path
        if not _path(document_id).is_file():
            return None
    document = await documents.find_one_and_update(
        {"_id": document_oid, "is_deleted": {"$ne": True}},
        {"$inc": {"history_version": 1}},
        return_document=True,
    )
    if not document or document.get("kind") not in VERSIONED_KINDS:
        return None

    version_number = int(document.get("history_version", 1))
    db = MongoClientManager.get_db()
    document_id = str(document["_id"])
    sheets = []
    images = []
    excel_bytes = None
    if document.get("kind") == "spreadsheet":
        sheets = await db["drive_sheets"].find({"document_id": document_id}).to_list(length=None)
        images = await db["drive_sheet_images"].find({"document_id": document_id}).to_list(length=None)
    elif document.get("kind") == "excel":
        from app.routers.drive_excel import _path
        workbook_path = _path(document_id)
        if workbook_path.is_file():
            excel_bytes = await asyncio.to_thread(workbook_path.read_bytes)

    path = _version_path(document_id, version_number)
    try:
        await asyncio.to_thread(_write_version_archive, path, document, sheets, images, excel_bytes)
        version = {
            "document_id": document_id,
            "version_number": version_number,
            "document_title": document.get("title", ""),
            "kind": document.get("kind"),
            "content_signature_hash": _drive_version_content_hash(
                document, sheets, images, excel_bytes,
            ),
            "actor_id": actor_id,
            "actor_name": actor_name,
            "snapshot_path": str(path),
            "occurred_at": datetime.now(timezone.utc),
        }
        result = await _version_collection().insert_one(version)
        version["_id"] = result.inserted_id
        return version
    except Exception:
        logging.exception("Unable to save drive document version for %s", document_id)
        path.unlink(missing_ok=True)
        return None


async def record_drive_document_history(
    document_id: str,
    document_title: str,
    action: str,
    *,
    actor_id: str | None,
    actor_name: str,
    owner_id: str,
    details: dict | None = None,
    version: int | None = None,
    capture_version: bool = False,
    version_snapshot: dict | None = None,
) -> None:
    if capture_version and version_snapshot is None:
        try:
            version_snapshot = await capture_drive_document_version(
                document_id, actor_id=actor_id, actor_name=actor_name,
            )
        except Exception:
            logging.exception("Unable to capture drive document version for %s", document_id)
    await _history_collection().insert_one({
        "document_id": document_id,
        "document_title": document_title,
        "action": action,
        "actor_id": actor_id,
        "actor_name": actor_name,
        "owner_id": owner_id,
        "details": details or {},
        "version": version,
        "version_id": str(version_snapshot["_id"]) if version_snapshot else None,
        "snapshot_version": version_snapshot.get("version_number") if version_snapshot else None,
        "occurred_at": datetime.now(timezone.utc),
    })


async def ensure_drive_document_version_baseline(
    document_id: str,
    document: dict,
    *,
    actor_id: str,
    actor_name: str,
) -> None:
    """Keep the pre-change state as the first adoptable version for older files."""
    if document.get("kind") not in VERSIONED_KINDS:
        return
    if await _version_collection().find_one({"document_id": document_id}):
        return
    snapshot = await capture_drive_document_version(
        document_id, actor_id=actor_id, actor_name=actor_name,
    )
    if not snapshot:
        return
    await _history_collection().insert_one({
        "document_id": document_id,
        "document_title": document.get("title", ""),
        "action": "기준 버전 보존",
        "actor_id": actor_id,
        "actor_name": actor_name,
        "owner_id": document.get("owner_id", actor_id),
        "details": {},
        "version": document.get("version", 1),
        "version_id": str(snapshot["_id"]),
        "snapshot_version": snapshot.get("version_number"),
        "occurred_at": datetime.now(timezone.utc),
    })


def _drive_version_content_signature(
    document: dict,
    sheets: list[dict],
    images: list[dict],
    workbook_bytes: bytes | None,
) -> str:
    """Compare user-visible document data while ignoring revisions and timestamps."""
    fields = ("kind", "title", "content", "doc_type", "tags", "file_name", "file_size")
    signature: dict = {key: document.get(key) for key in fields}
    if document.get("kind") == "spreadsheet":
        image_hashes = {
            str(image.get("_id")): hashlib.sha256(image.get("content", b"")).hexdigest()
            for image in images
        }
        normalized_sheets = []
        for sheet in sorted(sheets, key=lambda item: str(item.get("tab", ""))):
            normalized_cells = {}
            for key, cell in sorted((sheet.get("cells") or {}).items()):
                if not isinstance(cell, dict):
                    continue
                image_hash = image_hashes.get(str(cell.get("image"))) if cell.get("image") else None
                value = cell.get("value", "")
                if value not in (None, "") or image_hash:
                    normalized_cells[key] = {"value": value, "image": image_hash}
            normalized_sheets.append({
                "tab": sheet.get("tab", ""),
                "rows": sheet.get("rows", 20),
                "columns": sheet.get("columns", 8),
                "tabs": sheet.get("tabs") or [],
                "cells": normalized_cells,
            })
        signature["sheets"] = normalized_sheets
    elif document.get("kind") == "excel":
        signature["workbook"] = _excel_version_content_signature(workbook_bytes)
    return json.dumps(signature, ensure_ascii=False, sort_keys=True, default=str)


def _drive_version_content_hash(
    document: dict,
    sheets: list[dict],
    images: list[dict],
    workbook_bytes: bytes | None,
) -> str:
    signature = _drive_version_content_signature(document, sheets, images, workbook_bytes)
    return hashlib.sha256(signature.encode("utf-8")).hexdigest()


def _excel_version_content_signature(workbook_bytes: bytes | None) -> dict | None:
    if workbook_bytes is None:
        return None
    fallback = {"sha256": hashlib.sha256(workbook_bytes).hexdigest()}
    workbook = None
    try:
        from openpyxl import load_workbook
        workbook = load_workbook(BytesIO(workbook_bytes), data_only=False, read_only=True)
        normalized_sheets = []
        total_cells = 0
        for worksheet in workbook.worksheets:
            max_row = max(worksheet.max_row or 1, 1)
            max_column = max(worksheet.max_column or 1, 1)
            total_cells += max_row * max_column
            if total_cells > 250000:
                return fallback
            cells = {}
            for row in worksheet.iter_rows(max_row=max_row, max_col=max_column):
                for cell in row:
                    if cell.value is not None and cell.value != "":
                        cells[cell.coordinate] = {"value": cell.value, "type": cell.data_type}
            normalized_sheets.append({"name": worksheet.title, "cells": cells})
        return {"sheets": normalized_sheets}
    except Exception:
        return fallback
    finally:
        if workbook is not None:
            workbook.close()


def _read_drive_version_archive(path: Path) -> tuple[dict, list[dict], list[dict], bytes | None]:
    with ZipFile(path, "r") as archive:
        saved_document = json_util.loads(archive.read("document.json"))
        saved_sheets = [
            json_util.loads(archive.read(name)) for name in archive.namelist()
            if name.startswith("sheets/") and name.endswith(".json")
        ]
        saved_images = [
            json_util.loads(archive.read(name)) for name in archive.namelist()
            if name.startswith("images/") and name.endswith(".json")
        ]
        workbook_bytes = archive.read("workbook.xlsx") if "workbook.xlsx" in archive.namelist() else None
    return saved_document, saved_sheets, saved_images, workbook_bytes


async def _drive_version_matches_current(
    document_id: str,
    document: dict,
    saved_document: dict,
    saved_sheets: list[dict],
    saved_images: list[dict],
    saved_workbook_bytes: bytes | None,
) -> bool:
    current_sheets: list[dict] = []
    current_images: list[dict] = []
    current_workbook_bytes = None
    if document.get("kind") == "spreadsheet":
        db = MongoClientManager.get_db()
        current_sheets = await db["drive_sheets"].find({"document_id": document_id}).to_list(length=None)
        current_images = await db["drive_sheet_images"].find({"document_id": document_id}).to_list(length=None)
    elif document.get("kind") == "excel":
        from app.routers.drive_excel import _path
        workbook_path = _path(document_id)
        if workbook_path.is_file():
            current_workbook_bytes = await asyncio.to_thread(workbook_path.read_bytes)
    return _drive_version_content_hash(
        document, current_sheets, current_images, current_workbook_bytes,
    ) == _drive_version_content_hash(
        saved_document, saved_sheets, saved_images, saved_workbook_bytes,
    )


async def _drive_current_content_hash(document_id: str, document: dict) -> str:
    current_sheets: list[dict] = []
    current_images: list[dict] = []
    current_workbook_bytes = None
    if document.get("kind") == "spreadsheet":
        db = MongoClientManager.get_db()
        current_sheets = await db["drive_sheets"].find({"document_id": document_id}).to_list(length=None)
        current_images = await db["drive_sheet_images"].find({"document_id": document_id}).to_list(length=None)
    elif document.get("kind") == "excel":
        from app.routers.drive_excel import _path
        workbook_path = _path(document_id)
        if workbook_path.is_file():
            current_workbook_bytes = await asyncio.to_thread(workbook_path.read_bytes)
    return _drive_version_content_hash(
        document, current_sheets, current_images, current_workbook_bytes,
    )


async def capture_drive_document_version_if_changed(
    document_id: str,
    *,
    actor_id: str | None,
    actor_name: str,
) -> dict | None:
    """Capture only the first new content state after the last saved version."""
    document = await _collection().find_one({
        "_id": parse_oid(document_id, "Invalid document ID."),
        "is_deleted": {"$ne": True},
    })
    if not document or document.get("kind") not in VERSIONED_KINDS:
        return None
    current_hash = await _drive_current_content_hash(document_id, document)
    versions = _version_collection()
    latest = await versions.find_one(
        {"document_id": document_id}, sort=[("version_number", -1)],
    )
    if latest:
        latest_hash = latest.get("content_signature_hash")
        if not latest_hash:
            snapshot_path = Path(latest.get("snapshot_path") or _version_path(
                document_id, int(latest["version_number"]),
            ))
            if snapshot_path.is_file():
                try:
                    snapshot = await asyncio.to_thread(_read_drive_version_archive, snapshot_path)
                    latest_hash = _drive_version_content_hash(*snapshot)
                    await versions.update_one(
                        {"_id": latest["_id"]},
                        {"$set": {"content_signature_hash": latest_hash}},
                    )
                except (OSError, ValueError, KeyError, BadZipFile):
                    logging.exception("Unable to compare latest saved drive version for %s", document_id)
        if latest_hash == current_hash:
            return None
    return await capture_drive_document_version(
        document_id, actor_id=actor_id, actor_name=actor_name,
    )


def _excel_column_name(index: int) -> str:
    result = ""
    number = index + 1
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _excel_history_grid(saved: bytes, current: bytes | None) -> dict:
    """Read two saved workbooks without executing formulas or expanding a dense grid."""
    from contextlib import ExitStack
    from itertools import zip_longest
    from openpyxl import load_workbook

    def rows(sheet):
        if sheet is None:
            return iter(())
        # Some files omit dimensions or report only A1. Read actual cells.
        sheet.reset_dimensions()
        return sheet.iter_rows(max_row=2001, max_col=101)

    def value(cell):
        if cell is None or cell.value is None or cell.value == "":
            return None
        return str(getattr(cell.value, "text", cell.value))

    result = {"sheets": [], "has_current": current is not None, "truncated": False}
    remaining = 30000
    characters = 1500000
    with ExitStack() as stack:
        def read(content):
            if content is None:
                return {}
            book = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
            stack.callback(book.close)
            return {sheet.title: sheet for sheet in book.worksheets}

        old, new = read(saved), read(current)
        names = list(dict.fromkeys([*old, *new]))
        if len(names) > 20:
            result["truncated"] = True
        for name in names[:20]:
            left, right = old.get(name), new.get(name)
            cells = []
            result["sheets"].append({
                "name": name, "cells": cells, "in_version": left is not None,
                "in_current": right is not None,
            })
            for sheet in (left, right):
                if sheet is not None and ((sheet.max_row or 0) > 2000 or (sheet.max_column or 0) > 100):
                    result["truncated"] = True
            for r, pair in enumerate(zip_longest(rows(left), rows(right), fillvalue=()), 1):
                if r > 2000:
                    result["truncated"] = True
                    break
                for col, (a, b) in enumerate(zip_longest(*pair), 1):
                    before, after = value(a), value(b)
                    if before is None and after is None:
                        continue
                    if col > 100:
                        result["truncated"] = True
                        break
                    characters -= len(before or "") + len(after or "")
                    if remaining <= 0 or characters < 0:
                        result["truncated"] = True
                        return result
                    remaining -= 1
                    cells.append([r, col, before, after])
    return result


def _drive_version_preview_text(
    document: dict,
    sheets: list[dict],
    workbook_bytes: bytes | None,
) -> tuple[str, bool]:
    kind = document.get("kind")
    if kind == "post":
        text = unescape(re.sub(r"<[^>]*>", " ", str(document.get("content", ""))))
        text = re.sub(r"[ \t]+", " ", text).strip()
    elif kind in {"mindmap", "diagram"}:
        text = str(document.get("content", ""))
        try:
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            pass
    elif kind == "spreadsheet":
        lines: list[str] = []
        tabs = next((sheet.get("tabs") for sheet in sheets if sheet.get("tab") == "main"), []) or []
        names = {str(tab.get("id")): str(tab.get("name", tab.get("id", "시트"))) for tab in tabs}
        ordered = sorted(sheets, key=lambda item: (0 if item.get("tab") == "main" else 1, str(item.get("tab", ""))))
        value_count = 0
        for sheet in ordered:
            cells = sheet.get("cells") or {}
            visible_cells = []
            for key, cell in cells.items():
                if not isinstance(cell, dict):
                    continue
                value = cell.get("value", "")
                if value not in (None, "") or cell.get("image"):
                    try:
                        row, column = (int(part) for part in key.split(":", 1))
                        address = f"{_excel_column_name(column)}{row + 1}"
                    except (TypeError, ValueError):
                        address = key
                    shown = str(value).replace("\r", " ").replace("\n", " ")[:500]
                    if cell.get("image"):
                        shown = f"{shown} [이미지]".strip()
                    visible_cells.append((key, f"{address}: {shown}"))
            if visible_cells:
                lines.append(f"[{names.get(str(sheet.get('tab')), str(sheet.get('tab', '시트')))}]")
                for _, line in sorted(visible_cells):
                    if value_count >= 200:
                        return "\n".join(lines), True
                    lines.append(line)
                    value_count += 1
        text = "\n".join(lines)
    elif kind == "excel":
        if not workbook_bytes:
            return "엑셀 데이터가 없는 버전입니다.", False
        from openpyxl import load_workbook
        workbook = load_workbook(BytesIO(workbook_bytes), data_only=False, read_only=True)
        lines = []
        value_count = 0
        try:
            for worksheet in workbook.worksheets:
                lines.append(f"[{worksheet.title}]")
                max_row = min(worksheet.max_row or 1, 1000)
                max_column = min(worksheet.max_column or 1, 100)
                for row in worksheet.iter_rows(max_row=max_row, max_col=max_column):
                    for cell in row:
                        if cell.value is None or cell.value == "":
                            continue
                        value = str(cell.value).replace("\r", " ").replace("\n", " ")[:500]
                        lines.append(f"{cell.coordinate}: {value}")
                        value_count += 1
                        if value_count >= 200:
                            return "\n".join(lines), True
        finally:
            workbook.close()
        text = "\n".join(lines)
    elif kind == "archive":
        name = document.get("file_name") or "파일명 없음"
        size = document.get("file_size")
        text = f"압축 파일: {name}" + (f"\n크기: {size:,}바이트" if isinstance(size, int) else "")
    else:
        text = str(document.get("content", ""))
    max_chars = 20000
    return text[:max_chars], len(text) > max_chars


def _preset_collection():
    # Reuse 9002's per-user preset collection so existing presets are available here too.
    return MongoClientManager.get_db()["board_post_presets"]


def _drive_document_type_defaults() -> dict[str, tuple[str, str]]:
    # "사람" and "빠른 기록" are intentionally omitted, matching the shared-board options.
    return {
        value: (label, template)
        for label, value, template in BOARD_DOCUMENT_TYPE_DEFAULTS
        if value not in {"person", "inbox"}
    }


async def _configured_drive_doc_type(value: str | None, *, allow_inactive: bool = False) -> str:
    normalized = (value or "none").strip().lower()
    defaults = _drive_document_type_defaults()
    if normalized == "none":
        return normalized
    if normalized in {"person", "inbox"}:
        raise HTTPException(status_code=400, detail="지원하지 않는 문서 유형입니다.")
    category = await MongoClientManager.get_env_categories_collection().find_one({"key": "board_document_types"})
    if not category:
        if normalized not in defaults:
            raise HTTPException(status_code=400, detail="지원하지 않는 문서 유형입니다.")
        return normalized
    item = next((
        entry for entry in category.get("items", [])
        if str(entry.get("value") or entry.get("id") or "").strip().lower() == normalized
    ), None)
    # Keep the neutral type and built-in resolution type available, as in the 9002 board.
    if not item and normalized in {"none", "resolution"}:
        return normalized
    if not item:
        raise HTTPException(status_code=400, detail="환경설정에 등록된 문서 유형을 선택해 주세요.")
    if not allow_inactive and not item.get("is_active", True):
        raise HTTPException(status_code=400, detail="사용 중지된 문서 유형은 새 문서에 지정할 수 없습니다.")
    return normalized


def _visible_query(user_id: str) -> dict:
    return {"$or": [{"owner_id": user_id}, {"is_shared": True}], "is_deleted": {"$ne": True}}


def _visible_folder_query(user_id: str) -> dict:
    return {"$or": [{"owner_id": user_id}, {"is_shared": True}], "is_deleted": {"$ne": True}}


async def get_accessible_drive_document(document_id: str, user: UserPublic, *, require_edit: bool = False) -> dict:
    user_id = str(user.id)
    doc = await _collection().find_one({
        "_id": parse_oid(document_id, "잘못된 문서 ID입니다."),
        **_visible_query(user_id),
    })
    if not doc:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    can_edit = doc.get("owner_id") == user_id or (
        doc.get("is_shared", False) and user_id in {str(item) for item in doc.get("editor_ids", [])}
    )
    if require_edit and not can_edit:
        raise HTTPException(status_code=403, detail="문서를 수정할 권한이 없습니다.")
    return doc


def _to_out(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "kind": doc["kind"],
        "title": doc["title"],
        "content": doc.get("content", ""),
        "search_text": doc.get("search_text", ""),
        "doc_type": doc.get("doc_type", "none"),
        "owner_id": doc["owner_id"],
        "owner_name": doc.get("owner_name", ""),
        "is_shared": doc.get("is_shared", False),
        "editor_ids": doc.get("editor_ids", []),
        "editor_names": doc.get("editor_names", {}),
        "tags": doc.get("tags", []),
        "parent_id": doc.get("parent_id"),
        "folder_id": doc.get("folder_id"),
        "version": doc.get("version", 1),
        "created_at": doc["created_at"],
        "updated_at": doc["updated_at"],
        "last_saved_by": doc.get("last_saved_by"),
        "last_saved_user_id": doc.get("last_saved_user_id"),
        "last_saved_at": doc.get("last_saved_at"),
        "deleted_at": doc.get("deleted_at"),
        "deleted_by": doc.get("deleted_by"),
        "file_name": doc.get("file_name"),
        "file_size": doc.get("file_size"),
    }


async def _validated_editors(editor_ids: list[str], owner_id: str) -> dict[str, str]:
    if len(editor_ids) != len(set(editor_ids)) or owner_id in editor_ids or len(editor_ids) > 30:
        raise HTTPException(status_code=400, detail="편집자 목록을 확인해 주세요.")
    if not editor_ids:
        return {}
    ids = [parse_oid(value, "잘못된 편집자 ID입니다.") for value in editor_ids]
    docs = await MongoClientManager.get_users_collection().find({
        "_id": {"$in": ids}, "is_blocked": {"$ne": True},
    }, {"full_name": 1, "email": 1}).to_list(None)
    if len(docs) != len(ids):
        raise HTTPException(status_code=400, detail="선택한 편집자를 찾을 수 없습니다.")
    return {str(doc["_id"]): doc.get("full_name") or doc.get("email", "") for doc in docs}


def _normalize_tags(tags: list[str]) -> list[str]:
    result: list[str] = []
    for value in tags:
        tag = value.strip()
        if not tag or len(tag) > 40:
            raise HTTPException(status_code=400, detail="태그는 1~40자로 입력해 주세요.")
        if tag not in result:
            result.append(tag)
    return result


async def _validate_parent(parent_id: str | None, owner_id: str, is_shared: bool,
                           document_id: str | None = None) -> None:
    if not parent_id:
        return
    if parent_id == document_id:
        raise HTTPException(status_code=400, detail="문서를 자신의 상위 문서로 지정할 수 없습니다.")
    parent = await _collection().find_one({
        "_id": parse_oid(parent_id, "잘못된 상위 문서 ID입니다."), "owner_id": owner_id,
        "is_deleted": {"$ne": True},
    })
    if not parent:
        raise HTTPException(status_code=400, detail="상위 문서를 찾을 수 없습니다.")
    if is_shared and not parent.get("is_shared"):
        raise HTTPException(status_code=400, detail="공유 문서의 상위 문서도 공유 상태여야 합니다.")
    seen = {document_id}
    cursor = parent
    while cursor.get("parent_id"):
        ancestor_id = cursor["parent_id"]
        if ancestor_id in seen:
            raise HTTPException(status_code=400, detail="상위 문서가 순환 연결됩니다.")
        seen.add(ancestor_id)
        cursor = await _collection().find_one({
            "_id": parse_oid(ancestor_id), "owner_id": owner_id, "is_deleted": {"$ne": True},
        })
        if not cursor:
            break


async def _validate_document_folder(folder_id: str | None, is_shared: bool, user_id: str) -> None:
    if not folder_id:
        return
    folder = await _folder_collection().find_one({
        "_id": parse_oid(folder_id, "폴더 ID가 올바르지 않습니다."),
        **_visible_folder_query(user_id),
    })
    if not folder:
        raise HTTPException(status_code=400, detail="대상 폴더를 찾을 수 없거나 접근 권한이 없습니다.")
    folder_editors = {str(item) for item in (folder.get("editor_ids") or [])}
    if folder.get("owner_id") != user_id and user_id not in folder_editors:
        raise HTTPException(status_code=403, detail="이 폴더에 문서를 추가하거나 이동할 권한이 없습니다.")
    if is_shared and not folder.get("is_shared"):
        raise HTTPException(status_code=400, detail="공유 문서는 공유 폴더에만 둘 수 있습니다.")


def _folder_to_out(folder: dict) -> dict:
    return {
        "id": str(folder["_id"]),
        "title": folder["title"],
        "owner_id": folder["owner_id"],
        "owner_name": folder.get("owner_name", ""),
        "is_shared": folder.get("is_shared", False),
        "editor_ids": folder.get("editor_ids", []),
        "editor_names": folder.get("editor_names", {}),
        "parent_id": folder.get("parent_id"),
        "created_at": folder["created_at"],
        "updated_at": folder["updated_at"],
        "deleted_at": folder.get("deleted_at"),
        "deleted_by": folder.get("deleted_by"),
    }


async def _enrich_editor_names(records: list[dict]) -> None:
    """Fill missing editor labels for records created before editor_names was stored."""
    editor_ids = {
        str(editor_id)
        for record in records
        for editor_id in (record.get("editor_ids") or [])
        if ObjectId.is_valid(str(editor_id))
    }
    if not editor_ids:
        return

    user_ids = [ObjectId(editor_id) for editor_id in editor_ids]
    users = await MongoClientManager.get_users_collection().find(
        {"_id": {"$in": user_ids}}, {"full_name": 1, "email": 1},
    ).to_list(length=None)
    names = {
        str(user["_id"]): user.get("full_name") or user.get("email", "")
        for user in users
    }
    for record in records:
        editor_names = dict(record.get("editor_names") or {})
        for editor_id in (record.get("editor_ids") or []):
            key = str(editor_id)
            if not editor_names.get(key) and names.get(key):
                editor_names[key] = names[key]
        record["editor_names"] = editor_names


@router.get("/folders")
async def list_folders(current_user: UserPublic = Depends(get_current_user)):
    user_id = str(current_user.id)
    folders = await _folder_collection().find(_visible_folder_query(user_id)).sort("updated_at", -1).to_list(length=None)
    await _enrich_editor_names(folders)
    return [_folder_to_out(folder) for folder in folders]


@router.post("/folders", status_code=201)
async def create_folder(payload: DriveFolderInput, current_user: UserPublic = Depends(get_current_user)):
    user_id = str(current_user.id)
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Enter a folder name.")
    if not payload.is_shared and payload.editor_ids:
        raise HTTPException(status_code=400, detail="Turn on sharing before selecting editors.")
    editor_names = await _validated_editors(payload.editor_ids, user_id) if payload.is_shared else {}
    parent = None
    if payload.parent_id:
        parent = await _folder_collection().find_one({
            "_id": parse_oid(payload.parent_id, "Invalid parent folder ID."),
            **_visible_folder_query(user_id),
        })
        if not parent:
            raise HTTPException(status_code=400, detail="The parent folder is unavailable.")
        parent_editors = {str(item) for item in (parent.get("editor_ids") or [])}
        if parent.get("owner_id") != user_id and user_id not in parent_editors:
            raise HTTPException(status_code=403, detail="You cannot create a subfolder here.")
        if payload.is_shared and not parent.get("is_shared"):
            raise HTTPException(status_code=400, detail="A shared subfolder must be inside a shared folder.")
    now = datetime.now(timezone.utc)
    folder = {
        "title": title,
        "owner_id": user_id,
        "owner_name": current_user.full_name or current_user.email,
        "is_shared": payload.is_shared,
        "editor_ids": payload.editor_ids if payload.is_shared else [],
        "editor_names": editor_names,
        "parent_id": payload.parent_id,
        "created_at": now,
        "updated_at": now,
    }
    result = await _folder_collection().insert_one(folder)
    folder["_id"] = result.inserted_id
    return _folder_to_out(folder)


@router.patch("/folders/{folder_id}/title")
async def rename_folder(
    folder_id: str,
    payload: DriveFolderRenameInput,
    current_user: UserPublic = Depends(get_current_user),
):
    folder_oid = parse_oid(folder_id, "폴더 ID가 올바르지 않습니다.")
    folders = _folder_collection()
    folder = await folders.find_one({"_id": folder_oid, "is_deleted": {"$ne": True}})
    if not folder:
        raise HTTPException(status_code=404, detail="폴더를 찾을 수 없습니다.")
    user_id = str(current_user.id)
    if not current_user.is_admin and folder.get("owner_id") != user_id:
        raise HTTPException(status_code=403, detail="폴더 소유자 또는 관리자만 이름을 변경할 수 있습니다.")
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="폴더 이름을 입력해 주세요.")
    now = datetime.now(timezone.utc)
    await folders.update_one(
        {"_id": folder_oid, "is_deleted": {"$ne": True}},
        {"$set": {"title": title, "updated_at": now}},
    )
    folder["title"] = title
    folder["updated_at"] = now
    await _enrich_editor_names([folder])
    return _folder_to_out(folder)


@router.patch("/folders/{folder_id}/parent")
async def move_folder(
    folder_id: str,
    payload: DriveFolderMoveInput,
    current_user: UserPublic = Depends(get_current_user),
):
    folder_oid = parse_oid(folder_id, "폴더 ID가 올바르지 않습니다.")
    folders = _folder_collection()
    folder = await folders.find_one({"_id": folder_oid, "is_deleted": {"$ne": True}})
    if not folder:
        raise HTTPException(status_code=404, detail="폴더를 찾을 수 없습니다.")

    user_id = str(current_user.id)
    if not current_user.is_admin and folder.get("owner_id") != user_id:
        raise HTTPException(status_code=403, detail="폴더 소유자 또는 관리자만 이동할 수 있습니다.")

    parent = None
    if payload.parent_id:
        if payload.parent_id == folder_id:
            raise HTTPException(status_code=400, detail="폴더를 자기 자신의 하위로 이동할 수 없습니다.")
        parent = await folders.find_one({
            "_id": parse_oid(payload.parent_id, "상위 폴더 ID가 올바르지 않습니다."),
            **_visible_folder_query(user_id),
        })
        if not parent:
            raise HTTPException(status_code=400, detail="이동할 상위 폴더를 찾을 수 없습니다.")
        parent_editors = {str(item) for item in (parent.get("editor_ids") or [])}
        if not current_user.is_admin and parent.get("owner_id") != user_id and user_id not in parent_editors:
            raise HTTPException(status_code=403, detail="이 폴더 안으로 이동할 권한이 없습니다.")
        if folder.get("is_shared") and not parent.get("is_shared"):
            raise HTTPException(status_code=400, detail="공유 폴더는 공유 폴더 안으로만 이동할 수 있습니다.")

        # Walk upward from the target to prevent moving a folder into its own subtree.
        ancestor_id = payload.parent_id
        seen: set[str] = set()
        while ancestor_id and ancestor_id not in seen:
            if ancestor_id == folder_id:
                raise HTTPException(status_code=400, detail="폴더를 자신의 하위 폴더로 이동할 수 없습니다.")
            seen.add(ancestor_id)
            ancestor = await folders.find_one({"_id": parse_oid(ancestor_id), "is_deleted": {"$ne": True}})
            ancestor_id = str(ancestor.get("parent_id")) if ancestor and ancestor.get("parent_id") else None

    now = datetime.now(timezone.utc)
    await folders.update_one(
        {"_id": folder_oid, "is_deleted": {"$ne": True}},
        {"$set": {"parent_id": payload.parent_id, "updated_at": now}},
    )
    folder["parent_id"] = payload.parent_id
    folder["updated_at"] = now
    await _enrich_editor_names([folder])
    return _folder_to_out(folder)


@router.delete("/folders/{folder_id}", status_code=204)
async def delete_folder(folder_id: str, current_user: UserPublic = Depends(get_current_user)):
    await _move_folder_to_trash(
        folder_id,
        deleted_by=current_user.full_name or current_user.email,
        user_id=str(current_user.id),
        is_admin=current_user.is_admin,
    )


async def _move_folder_to_trash(
    folder_id: str,
    *,
    deleted_by: str,
    user_id: str,
    is_admin: bool,
) -> None:
    folder_oid = parse_oid(folder_id, "폴더 ID가 올바르지 않습니다.")
    folders = _folder_collection()
    folder = await folders.find_one({"_id": folder_oid, "is_deleted": {"$ne": True}})
    if not folder:
        raise HTTPException(status_code=404, detail="폴더를 찾을 수 없습니다.")
    if not is_admin and folder.get("owner_id") != user_id:
        raise HTTPException(status_code=403, detail="폴더 소유자 또는 관리자만 휴지통으로 이동할 수 있습니다.")
    if await folders.find_one({"parent_id": folder_id}):
        raise HTTPException(status_code=409, detail="하위 폴더를 먼저 이동하거나 삭제해 주세요.")
    if await _collection().find_one({"folder_id": folder_id}):
        raise HTTPException(status_code=409, detail="폴더 안의 문서를 먼저 다른 곳으로 이동해 주세요.")
    now = datetime.now(timezone.utc)
    result = await folders.update_one(
        {"_id": folder_oid, "is_deleted": {"$ne": True}},
        {"$set": {"is_deleted": True, "deleted_at": now, "deleted_by": deleted_by}},
    )
    if not result.matched_count:
        raise HTTPException(status_code=404, detail="폴더를 찾을 수 없습니다.")


@router.patch("/documents/{document_id}/folder")
async def move_document(document_id: str, payload: DriveDocumentMoveInput, current_user: UserPublic = Depends(get_current_user)):
    collection = _collection()
    user_id = str(current_user.id)
    document_oid = parse_oid(document_id, "문서 ID가 올바르지 않습니다.")
    document = await collection.find_one({"_id": document_oid, "owner_id": user_id, "is_deleted": {"$ne": True}})
    if not document:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없거나 이동 권한이 없습니다.")
    if payload.expected_version != document.get("version", 1):
        raise HTTPException(status_code=409, detail="문서가 변경되었습니다. 새로고침한 뒤 다시 시도해 주세요.")
    await _validate_document_folder(
        payload.folder_id,
        document.get("is_shared", False),
        user_id,
    )
    moved = await collection.find_one_and_update(
        {"_id": document_oid, "owner_id": user_id, "version": document.get("version", 1), "is_deleted": {"$ne": True}},
        {"$set": {"folder_id": payload.folder_id, "updated_at": datetime.now(timezone.utc)}, "$inc": {"version": 1}},
        return_document=True,
    )
    if not moved:
        raise HTTPException(status_code=409, detail="The document changed. Refresh and try again.")
    old_folder = await _folder_collection().find_one({"_id": parse_oid(document["folder_id"])}) if document.get("folder_id") else None
    new_folder = await _folder_collection().find_one({"_id": parse_oid(payload.folder_id)}) if payload.folder_id else None
    await record_drive_document_history(
        document_id, moved.get("title", ""), "폴더 이동",
        actor_id=user_id, actor_name=current_user.full_name or current_user.email,
        owner_id=document.get("owner_id", user_id), details={
            "from_folder_title": (old_folder or {}).get("title") or "내 드라이브",
            "to_folder_title": (new_folder or {}).get("title") or "내 드라이브",
        }, version=moved.get("version", document.get("version", 1)),
    )
    return _to_out(moved)


async def _delete_document(
    document_id: str,
    *,
    deleted_by: str,
    user_id: str,
    is_admin: bool,
) -> None:
    document_oid = parse_oid(document_id, "Invalid document ID.")
    documents = _collection()
    document = await documents.find_one({"_id": document_oid, "is_deleted": {"$ne": True}})
    if not document:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    if not is_admin and document.get("owner_id") != user_id:
        raise HTTPException(status_code=403, detail="문서 소유자 또는 관리자만 휴지통으로 이동할 수 있습니다.")
    if await documents.find_one({"parent_id": document_id, "is_deleted": {"$ne": True}}):
        raise HTTPException(status_code=409, detail="상위 문서로 연결된 하위 문서를 먼저 이동하거나 연결 해제해 주세요.")
    now = datetime.now(timezone.utc)
    result = await documents.update_one(
        {"_id": document_oid, "is_deleted": {"$ne": True}},
        {"$set": {"is_deleted": True, "deleted_at": now, "deleted_by": deleted_by}},
    )
    if not result.matched_count:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    await record_drive_document_history(
        document_id, document.get("title", ""), "휴지통 이동",
        actor_id=user_id, actor_name=deleted_by, owner_id=document.get("owner_id", user_id),
        version=document.get("version", 1),
    )


@router.get("/trash")
async def list_trash(current_user: UserPublic = Depends(get_current_user)):
    query: dict = {"is_deleted": True}
    if not current_user.is_admin:
        query["owner_id"] = str(current_user.id)
    documents = await _collection().find(query).sort("deleted_at", -1).to_list(length=500)
    folders = await _folder_collection().find(query).sort("deleted_at", -1).to_list(length=500)
    await _enrich_editor_names(documents)
    await _enrich_editor_names(folders)
    return {
        "documents": [_to_out(document) for document in documents],
        "folders": [_folder_to_out(folder) for folder in folders],
    }


@router.delete("/trash/documents/{document_id}/permanent", status_code=204)
async def permanently_delete_document(document_id: str, current_user: UserPublic = Depends(get_current_user)):
    document_oid = parse_oid(document_id, "문서 ID가 올바르지 않습니다.")
    documents = _collection()
    document = await documents.find_one({"_id": document_oid, "is_deleted": True})
    if not document:
        raise HTTPException(status_code=404, detail="휴지통에서 문서를 찾을 수 없습니다.")
    user_id = str(current_user.id)
    if not current_user.is_admin and document.get("owner_id") != user_id:
        raise HTTPException(status_code=403, detail="문서 소유자 또는 관리자만 영구 삭제할 수 있습니다.")
    document_id = str(document["_id"])
    if await documents.find_one({"parent_id": document_id}):
        raise HTTPException(status_code=409, detail="연결된 하위 문서를 먼저 영구 삭제하거나 연결 해제해 주세요.")

    await record_drive_document_history(
        document_id, document.get("title", ""), "영구 삭제",
        actor_id=user_id, actor_name=current_user.full_name or current_user.email,
        owner_id=document.get("owner_id", user_id), version=document.get("version", 1),
    )

    db = MongoClientManager.get_db()
    await db["drive_sheets"].delete_many({"document_id": document_id})
    await db["drive_sheet_images"].delete_many({"document_id": document_id})
    await db["drive_sheet_presence"].delete_many({"document_id": document_id})
    if document.get("kind") == "excel":
        from app.routers.drive_excel import remove_excel_file
        await asyncio.to_thread(remove_excel_file, document_id)
    elif document.get("kind") == "archive":
        await asyncio.to_thread(_archive_path(document_id).unlink, missing_ok=True)
    await remove_drive_document_versions(document_id)
    await documents.delete_one({"_id": document_oid, "is_deleted": True})


@router.delete("/trash/folders/{folder_id}/permanent", status_code=204)
async def permanently_delete_folder(folder_id: str, current_user: UserPublic = Depends(get_current_user)):
    folder_oid = parse_oid(folder_id, "폴더 ID가 올바르지 않습니다.")
    folders = _folder_collection()
    folder = await folders.find_one({"_id": folder_oid, "is_deleted": True})
    if not folder:
        raise HTTPException(status_code=404, detail="휴지통에서 폴더를 찾을 수 없습니다.")
    user_id = str(current_user.id)
    if not current_user.is_admin and folder.get("owner_id") != user_id:
        raise HTTPException(status_code=403, detail="폴더 소유자 또는 관리자만 영구 삭제할 수 있습니다.")
    folder_id = str(folder["_id"])
    if await folders.find_one({"parent_id": folder_id}) or await _collection().find_one({"folder_id": folder_id}):
        raise HTTPException(status_code=409, detail="폴더 안의 항목을 먼저 영구 삭제하거나 이동해 주세요.")
    await folders.delete_one({"_id": folder_oid, "is_deleted": True})


@router.post("/trash/documents/{document_id}/restore")
async def restore_document(document_id: str, current_user: UserPublic = Depends(get_current_user)):
    document_oid = parse_oid(document_id, "문서 ID가 올바르지 않습니다.")
    query: dict = {"_id": document_oid, "is_deleted": True}
    if not current_user.is_admin:
        query["owner_id"] = str(current_user.id)
    documents = _collection()
    document = await documents.find_one(query)
    if not document:
        raise HTTPException(status_code=404, detail="휴지통에서 문서를 찾을 수 없습니다.")
    if document.get("parent_id") and not await documents.find_one({
        "_id": parse_oid(document["parent_id"]), "is_deleted": {"$ne": True},
    }):
        raise HTTPException(status_code=409, detail="상위 문서를 먼저 복원해 주세요.")
    if document.get("folder_id") and not await _folder_collection().find_one({
        "_id": parse_oid(document["folder_id"]), "is_deleted": {"$ne": True},
    }):
        raise HTTPException(status_code=409, detail="문서가 들어 있던 폴더를 먼저 복원해 주세요.")
    restored = await documents.find_one_and_update(
        query,
        {"$set": {"is_deleted": False, "updated_at": datetime.now(timezone.utc)},
         "$unset": {"deleted_at": "", "deleted_by": "", "delete_reason": ""}},
        return_document=True,
    )
    if not restored:
        raise HTTPException(status_code=409, detail="문서 상태가 바뀌었습니다. 휴지통을 새로고침해 주세요.")
    await record_drive_document_history(
        document_id, restored.get("title", ""), "복원",
        actor_id=str(current_user.id), actor_name=current_user.full_name or current_user.email,
        owner_id=restored.get("owner_id", str(current_user.id)), version=restored.get("version", 1),
    )
    return _to_out(restored)


@router.post("/trash/folders/{folder_id}/restore")
async def restore_folder(folder_id: str, current_user: UserPublic = Depends(get_current_user)):
    folder_oid = parse_oid(folder_id, "폴더 ID가 올바르지 않습니다.")
    query: dict = {"_id": folder_oid, "is_deleted": True}
    if not current_user.is_admin:
        query["owner_id"] = str(current_user.id)
    folders = _folder_collection()
    folder = await folders.find_one(query)
    if not folder:
        raise HTTPException(status_code=404, detail="휴지통에서 폴더를 찾을 수 없습니다.")
    if folder.get("parent_id") and not await folders.find_one({
        "_id": parse_oid(folder["parent_id"]), "is_deleted": {"$ne": True},
    }):
        raise HTTPException(status_code=409, detail="상위 폴더를 먼저 복원해 주세요.")
    restored = await folders.find_one_and_update(
        query,
        {"$set": {"is_deleted": False, "updated_at": datetime.now(timezone.utc)},
         "$unset": {"deleted_at": "", "deleted_by": "", "delete_reason": ""}},
        return_document=True,
    )
    if not restored:
        raise HTTPException(status_code=409, detail="폴더 상태가 바뀌었습니다. 휴지통을 새로고침해 주세요.")
    return _folder_to_out(restored)


def _populate_file_sizes(docs: list[dict], excel_dir: Path) -> None:
    """Fill list metadata only, without changing saved documents or version signatures."""
    for doc in docs:
        kind = doc.get("kind")
        if kind in {"post", "mindmap", "diagram"}:
            doc["file_size"] = len((doc.get("content") or "").encode("utf-8"))
        elif kind in {"excel", "archive"}:
            document_id = str(doc["_id"])
            path = excel_dir / f"{document_id}.xlsx" if kind == "excel" else _archive_path(document_id)
            try:
                doc["file_size"] = path.stat().st_size
            except OSError:
                # A newly created workbook has no physical file until its first open.
                if kind == "excel":
                    doc["file_size"] = None


@router.get("/documents")
async def list_documents(current_user: UserPublic = Depends(get_current_user)):
    query = _visible_query(str(current_user.id))
    docs = [doc async for doc in _collection().find(query).sort("updated_at", -1)]
    spreadsheet_ids = [str(doc["_id"]) for doc in docs if doc.get("kind") == "spreadsheet"]
    if spreadsheet_ids:
        sheet_docs = await MongoClientManager.get_db()["drive_sheets"].find(
            {"document_id": {"$in": spreadsheet_ids}}, {"document_id": 1, "cells": 1},
        ).to_list(length=None)
        sizes: dict[str, int] = {}
        search_by_document: dict[str, list[str]] = {}
        for sheet in sheet_docs:
            key = sheet["document_id"]
            sizes[key] = sizes.get(key, 0) + len(BSON.encode(sheet.get("cells") or {}))
            text = " ".join(
                str(cell.get("value", "")) for cell in sheet.get("cells", {}).values()
                if isinstance(cell, dict) and cell.get("value")
            )
            if text:
                search_by_document.setdefault(sheet["document_id"], []).append(text)
        for doc in docs:
            if doc.get("kind") == "spreadsheet":
                doc["file_size"] = sizes.get(str(doc["_id"]), 0)
                # Keep list responses bounded while allowing workbook content search.
                doc["search_text"] = " ".join(search_by_document.get(str(doc["_id"]), []))[:100000]
    # Documents created before XLSX indexing was added still need a searchable snapshot.
    from app.routers.drive_excel import STORAGE, MAX_XLSX_BYTES, _workbook_search_text
    index_limit = asyncio.Semaphore(4)

    async def index_existing_excel(doc: dict) -> None:
        if doc.get("kind") != "excel" or doc.get("search_indexed") or doc.get("search_text"):
            return
        path = STORAGE / f"{doc['_id']}.xlsx"

        def read_index() -> str | None:
            try:
                if not path.is_file() or path.stat().st_size > MAX_XLSX_BYTES:
                    return None
                return _workbook_search_text(path.read_bytes())
            except Exception:
                return None

        async with index_limit:
            search_text = await asyncio.to_thread(read_index)
        if search_text is None:
            return
        doc["search_text"] = search_text
        await _collection().update_one(
            {"_id": doc["_id"], "kind": "excel", "search_indexed": {"$ne": True}},
            {"$set": {"search_text": search_text, "search_indexed": True}},
        )

    await asyncio.gather(*(index_existing_excel(doc) for doc in docs))
    await asyncio.to_thread(_populate_file_sizes, docs, STORAGE)
    await _enrich_editor_names(docs)
    return [_to_out(doc) for doc in docs]


@router.get("/document-types")
async def list_document_types(current_user: UserPublic = Depends(get_current_user)):
    del current_user
    defaults = _drive_document_type_defaults()
    category = await MongoClientManager.get_env_categories_collection().find_one({"key": "board_document_types"})
    if not category:
        return [
            {"label": label, "value": value, "is_active": True, "template": template}
            for value, (label, template) in defaults.items()
        ]
    result = []
    for item in category.get("items", []):
        value = str(item.get("value") or item.get("id") or "").strip().lower()
        if not value or value in {"person", "inbox"}:
            continue
        default_label, default_template = defaults.get(value, (item.get("label") or value, ""))
        result.append({
            "label": item.get("label") or default_label,
            "value": value,
            "is_active": item.get("is_active", True),
            "template": default_template,
        })
    present = {item["value"] for item in result}
    for value in ("none", "resolution"):
        if value not in present and value in defaults:
            label, template = defaults[value]
            result.append({"label": label, "value": value, "is_active": True, "template": template})
    return result


def _preset_to_out(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "name": doc["name"],
        "title": doc.get("title", ""),
        "content": doc.get("content", ""),
        "tags": doc.get("tags", []),
        "doc_type": doc.get("doc_type", "none"),
        "created_at": doc.get("created_at"),
    }


@router.get("/presets")
async def list_post_presets(current_user: UserPublic = Depends(get_current_user)):
    docs = await _preset_collection().find({"owner_id": str(current_user.id)}).sort("created_at", -1).to_list(length=100)
    return [_preset_to_out(doc) for doc in docs]


@router.post("/presets", status_code=201)
async def create_post_preset(payload: DrivePostPresetInput, current_user: UserPublic = Depends(get_current_user)):
    collection = _preset_collection()
    owner_id = str(current_user.id)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="프리셋 이름을 입력해 주세요.")
    if await collection.count_documents({"owner_id": owner_id}) >= 100:
        raise HTTPException(status_code=400, detail="프리셋은 최대 100개까지 저장할 수 있습니다.")
    if await collection.find_one({"owner_id": owner_id, "name": name}):
        raise HTTPException(status_code=409, detail="같은 이름의 프리셋이 이미 있습니다.")
    doc_type = await _configured_drive_doc_type(payload.doc_type, allow_inactive=True)
    doc = {
        "name": name,
        "title": payload.title,
        "content": payload.content,
        "tags": _normalize_tags(payload.tags),
        "doc_type": doc_type,
        "owner_id": owner_id,
        "created_at": datetime.now(timezone.utc),
    }
    result = await collection.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _preset_to_out(doc)


@router.delete("/presets/{preset_id}", status_code=204)
async def delete_post_preset(preset_id: str, current_user: UserPublic = Depends(get_current_user)):
    result = await _preset_collection().delete_one({
        "_id": parse_oid(preset_id, "잘못된 프리셋 ID입니다."),
        "owner_id": str(current_user.id),
    })
    if not result.deleted_count:
        raise HTTPException(status_code=404, detail="프리셋을 찾을 수 없습니다.")


@router.post("/documents", status_code=201)
async def create_document(payload: DriveDocumentInput, current_user: UserPublic = Depends(get_current_user)):
    if payload.kind == "archive":
        raise HTTPException(status_code=400, detail="압축파일은 파일 업로드로 등록해 주세요.")
    owner_id = str(current_user.id)
    doc_type = await _configured_drive_doc_type(payload.doc_type) if payload.kind == "post" else "none"
    if payload.kind != "post" and payload.doc_type != "none":
        raise HTTPException(status_code=400, detail="문서 유형은 게시물에서만 지정할 수 있습니다.")
    if not payload.is_shared and payload.editor_ids:
        raise HTTPException(status_code=400, detail="공유를 켠 뒤 편집자를 선택해 주세요.")
    editor_names = await _validated_editors(payload.editor_ids, owner_id) if payload.is_shared else {}
    await _validate_document_folder(payload.folder_id, payload.is_shared, owner_id)
    await _validate_parent(payload.parent_id, owner_id, payload.is_shared)
    now = datetime.now(timezone.utc)
    doc = {
        "kind": payload.kind,
        "title": payload.title.strip(),
        "content": payload.content,
        "doc_type": doc_type,
        "owner_id": owner_id,
        "owner_name": current_user.full_name or current_user.email,
        "is_shared": payload.is_shared,
        "editor_ids": payload.editor_ids,
        "editor_names": editor_names,
        "tags": _normalize_tags(payload.tags),
        "parent_id": payload.parent_id,
        "folder_id": payload.folder_id,
        "version": 1,
        "created_at": now,
        "updated_at": now,
    }
    if not doc["title"]:
        raise HTTPException(status_code=422, detail="제목을 입력해 주세요.")
    result = await _collection().insert_one(doc)
    doc["_id"] = result.inserted_id
    if payload.kind == "spreadsheet":
        document_id = str(result.inserted_id)
        await MongoClientManager.get_db()["drive_sheets"].insert_one({
            "_id": f"{document_id}:main", "document_id": document_id, "tab": "main",
            "rows": 20, "columns": 8, "version": 0, "cells": {},
            "tabs": [{"id": "main", "name": "Sheet1"}],
        })
    await record_drive_document_history(
        str(result.inserted_id), doc["title"], "생성",
        actor_id=owner_id, actor_name=current_user.full_name or current_user.email,
        owner_id=owner_id, version=doc["version"], capture_version=payload.kind in VERSIONED_KINDS,
    )
    return _to_out(doc)


@router.post("/archives", status_code=201)
async def upload_archive(
    file: UploadFile = File(...), is_shared: bool = Form(False),
    editor_ids: str = Form("[]"), tags: str = Form("[]"),
    folder_id: str | None = Form(None),
    current_user: UserPublic = Depends(get_current_user),
):
    file_name = Path(file.filename or "").name
    if not file_name or Path(file_name).suffix.lower() not in ARCHIVE_EXTENSIONS or len(file_name) > 255:
        raise HTTPException(status_code=400, detail="ZIP·7Z·RAR·TAR·GZ 파일만 업로드할 수 있습니다.")
    try:
        editors = json.loads(editor_ids)
        parsed_tags = json.loads(tags)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="편집자 또는 태그 형식이 올바르지 않습니다.")
    if not isinstance(editors, list) or not all(isinstance(value, str) for value in editors):
        raise HTTPException(status_code=400, detail="편집자 목록이 올바르지 않습니다.")
    if not isinstance(parsed_tags, list) or len(parsed_tags) > MAX_DRIVE_TAGS or not all(isinstance(value, str) for value in parsed_tags):
        raise HTTPException(status_code=400, detail="태그 목록이 올바르지 않습니다.")
    user_id = str(current_user.id)
    if not is_shared and editors:
        raise HTTPException(status_code=400, detail="공유를 켠 뒤 편집자를 선택해 주세요.")
    editor_names = await _validated_editors(editors, user_id) if is_shared else {}
    await _validate_document_folder(folder_id, is_shared, user_id)
    document_id = str(ObjectId())
    path = _archive_path(document_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with path.open("xb") as target:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_ARCHIVE_BYTES:
                    raise HTTPException(status_code=413, detail="압축파일은 2GB 이하만 업로드할 수 있습니다.")
                target.write(chunk)
        if not size:
            raise HTTPException(status_code=400, detail="빈 파일은 업로드할 수 없습니다.")
        now = datetime.now(timezone.utc)
        doc = {
            "_id": ObjectId(document_id), "kind": "archive", "title": file_name[:200],
            "content": "", "doc_type": "none", "file_name": file_name, "file_size": size,
            "owner_id": user_id, "owner_name": current_user.full_name or current_user.email,
            "is_shared": is_shared, "editor_ids": editors, "editor_names": editor_names,
            "tags": _normalize_tags(parsed_tags), "parent_id": None, "folder_id": folder_id,
            "version": 1, "created_at": now, "updated_at": now,
        }
        await _collection().insert_one(doc)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    await record_drive_document_history(
        document_id, doc["title"], "파일 업로드",
        actor_id=user_id, actor_name=current_user.full_name or current_user.email,
        owner_id=user_id, details={"file_name": file_name, "file_size": size},
        version=doc["version"], capture_version=True,
    )
    return _to_out(doc)


@router.get("/documents/{document_id}/archive")
async def download_archive(document_id: str, current_user: UserPublic = Depends(get_current_user)):
    doc = await get_accessible_drive_document(document_id, current_user)
    if doc.get("kind") != "archive":
        raise HTTPException(status_code=404, detail="압축파일을 찾을 수 없습니다.")
    path = _archive_path(document_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="저장된 파일을 찾을 수 없습니다.")
    return FileResponse(path, media_type="application/octet-stream", filename=doc["file_name"])


@router.get("/documents/{document_id}")
async def get_document(document_id: str, current_user: UserPublic = Depends(get_current_user)):
    doc = await _collection().find_one({
        "_id": parse_oid(document_id, "잘못된 문서 ID입니다."),
        **_visible_query(str(current_user.id)),
    })
    if not doc:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    await _enrich_editor_names([doc])
    return _to_out(doc)


@router.get("/documents/{document_id}/history")
async def list_document_history(document_id: str, current_user: UserPublic = Depends(get_current_user)):
    document_oid = parse_oid(document_id, "잘못된 문서 ID입니다.")
    user_id = str(current_user.id)
    document = await _collection().find_one({"_id": document_oid})
    history = _history_collection()
    if document:
        can_view = current_user.is_admin or document.get("owner_id") == user_id
        if not document.get("is_deleted") and document.get("is_shared"):
            can_view = True
        if not can_view:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    else:
        prior = await history.find_one({
            "document_id": document_id,
            "$or": [{"owner_id": user_id}, {"actor_id": user_id}],
        })
        if not current_user.is_admin and not prior:
            raise HTTPException(status_code=404, detail="문서 이력을 찾을 수 없습니다.")

    query = {"document_id": document_id}
    if not current_user.is_admin and not document:
        query["$or"] = [{"owner_id": user_id}, {"actor_id": user_id}]
    if document and not document.get("is_deleted") and document.get("kind") in VERSIONED_KINDS:
        can_edit = document.get("owner_id") == user_id or user_id in {
            str(editor_id) for editor_id in document.get("editor_ids", [])
        }
        if can_edit:
            await ensure_drive_document_version_baseline(
                document_id, document, actor_id=user_id,
                actor_name=current_user.full_name or current_user.email,
            )
    entries = await history.find(query).sort("occurred_at", -1).to_list(length=500)
    matches_by_version_id: dict[str, bool] = {}
    if document and not document.get("is_deleted") and document.get("kind") in VERSIONED_KINDS:
        version_object_ids = []
        for entry in entries:
            version_id = entry.get("version_id")
            if version_id:
                try:
                    version_object_ids.append(ObjectId(version_id))
                except Exception:
                    continue
        if version_object_ids:
            current_hash = await _drive_current_content_hash(document_id, document)
            version_records = await _version_collection().find({
                "_id": {"$in": version_object_ids},
                "document_id": document_id,
            }).to_list(length=500)
            for version_record in version_records:
                version_id = str(version_record["_id"])
                version_hash = version_record.get("content_signature_hash")
                if not version_hash:
                    snapshot_path = Path(version_record.get("snapshot_path") or _version_path(
                        document_id, int(version_record["version_number"]),
                    ))
                    if snapshot_path.is_file():
                        try:
                            snapshot = await asyncio.to_thread(_read_drive_version_archive, snapshot_path)
                            version_hash = _drive_version_content_hash(*snapshot)
                            await _version_collection().update_one(
                                {"_id": version_record["_id"]},
                                {"$set": {"content_signature_hash": version_hash}},
                            )
                        except (OSError, ValueError, KeyError, BadZipFile):
                            logging.exception("Unable to compare saved drive version %s", version_id)
                            continue
                if version_hash:
                    matches_by_version_id[version_id] = version_hash == current_hash
    return [{
        "id": str(entry["_id"]),
        "document_id": entry.get("document_id", document_id),
        "document_title": entry.get("document_title", ""),
        "action": entry.get("action", ""),
        "actor_name": entry.get("actor_name", ""),
        "occurred_at": entry.get("occurred_at"),
        "details": entry.get("details") or {},
        "version": entry.get("version"),
        "version_id": entry.get("version_id"),
        "snapshot_version": entry.get("snapshot_version"),
        "matches_current": matches_by_version_id.get(entry.get("version_id")),
    } for entry in entries]


@router.post("/documents/{document_id}/history/{version_id}/adopt")
async def adopt_document_version(
    document_id: str,
    version_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    document = await get_accessible_drive_document(document_id, current_user, require_edit=True)
    version_oid = parse_oid(version_id, "Invalid document version ID.")
    version = await _version_collection().find_one({"_id": version_oid, "document_id": document_id})
    if not version:
        raise HTTPException(status_code=404, detail="Adoptable version not found.")
    path = _version_path(document_id, int(version["version_number"]))
    if not path.is_file():
        raise HTTPException(status_code=410, detail="The saved version snapshot is no longer available.")
    try:
        saved_document, saved_sheets, saved_images, workbook_bytes = _read_drive_version_archive(path)
        if saved_document.get("kind") != document.get("kind"):
            raise HTTPException(status_code=409, detail="The version belongs to a different document type.")
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        raise HTTPException(status_code=500, detail="The saved version could not be read.") from exc

    if await _drive_version_matches_current(
        document_id, document, saved_document, saved_sheets, saved_images, workbook_bytes,
    ):
        raise HTTPException(status_code=409, detail="선택한 버전과 현재 문서 내용이 같아 채택할 필요가 없습니다.")

    doc_oid = parse_oid(document_id, "Invalid document ID.")
    current_version = document.get("version", 1)
    set_fields = {
        key: saved_document[key]
        for key in ("title", "content", "doc_type", "tags", "search_text", "file_name", "file_size")
        if key in saved_document
    }
    set_fields["updated_at"] = datetime.now(timezone.utc)
    workbook_path = None
    temporary = None
    if document.get("kind") == "excel":
        from app.routers.drive_excel import MAX_XLSX_BYTES, _path, _workbook_search_text
        if workbook_bytes is None or len(workbook_bytes) > MAX_XLSX_BYTES:
            raise HTTPException(status_code=410, detail="The saved workbook snapshot is unavailable or too large.")
        try:
            set_fields["search_text"] = await asyncio.to_thread(_workbook_search_text, workbook_bytes)
        except Exception as exc:
            raise HTTPException(status_code=500, detail="The saved workbook is invalid.") from exc
        set_fields["search_indexed"] = True
        workbook_path = _path(document_id)
        workbook_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = workbook_path.with_suffix(".restore.tmp")
        await asyncio.to_thread(temporary.write_bytes, workbook_bytes)

    restored = await _collection().find_one_and_update(
        {"_id": doc_oid, "version": current_version, "is_deleted": {"$ne": True}},
        {"$set": set_fields, "$inc": {"version": 1}},
        return_document=True,
    )
    if not restored:
        if temporary:
            temporary.unlink(missing_ok=True)
        raise HTTPException(status_code=409, detail="The document changed. Refresh before adopting this version.")
    if document.get("kind") == "spreadsheet":
        db = MongoClientManager.get_db()
        previous_sheets = await db["drive_sheets"].find({"document_id": document_id}).to_list(length=None)
        next_sheet_version = 1 + max((int(sheet.get("version", 0)) for sheet in previous_sheets), default=0)
        next_cell_revision = 1 + max((
            int(cell.get("revision", 0))
            for sheet in previous_sheets
            for cell in sheet.get("cells", {}).values()
            if isinstance(cell, dict)
        ), default=0)
        for sheet in saved_sheets:
            sheet["version"] = next_sheet_version
            for cell in sheet.get("cells", {}).values():
                if isinstance(cell, dict):
                    cell["revision"] = next_cell_revision
        await db["drive_sheet_images"].delete_many({"document_id": document_id})
        await db["drive_sheets"].delete_many({"document_id": document_id})
        if saved_images:
            await db["drive_sheet_images"].insert_many(saved_images)
        if saved_sheets:
            await db["drive_sheets"].insert_many(saved_sheets)
    elif document.get("kind") == "excel" and temporary and workbook_path:
        await asyncio.to_thread(temporary.replace, workbook_path)
    await record_drive_document_history(
        document_id, restored.get("title", ""), f"v{version['version_number']} 버전 채택",
        actor_id=str(current_user.id), actor_name=current_user.full_name or current_user.email,
        owner_id=restored.get("owner_id", str(current_user.id)),
        details={"adopted_version": version["version_number"]},
        version=restored.get("version", 1), capture_version=True,
    )
    return _to_out(restored)


@router.get("/documents/{document_id}/history/{version_id}/preview")
async def preview_document_version(
    document_id: str,
    version_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    document_oid = parse_oid(document_id, "잘못된 문서 ID입니다.")
    version_oid = parse_oid(version_id, "Invalid document version ID.")
    document = await _collection().find_one({"_id": document_oid})
    user_id = str(current_user.id)
    if not document or (
        not current_user.is_admin
        and document.get("owner_id") != user_id
        and (document.get("is_deleted") or not document.get("is_shared"))
    ):
        raise HTTPException(status_code=404, detail="문서 버전을 찾을 수 없습니다.")
    version = await _version_collection().find_one({"_id": version_oid, "document_id": document_id})
    if not version:
        raise HTTPException(status_code=404, detail="문서 버전을 찾을 수 없습니다.")
    path = _version_path(document_id, int(version["version_number"]))
    if not path.is_file():
        raise HTTPException(status_code=410, detail="저장된 버전 내용을 찾을 수 없습니다.")
    try:
        saved_document, saved_sheets, saved_images, workbook_bytes = await asyncio.to_thread(_read_drive_version_archive, path)
        if saved_document.get("kind") != document.get("kind"):
            raise HTTPException(status_code=409, detail="문서 유형이 현재 파일과 다릅니다.")
        grid = None
        if workbook_bytes and document.get("kind") == "excel":
            from app.routers.drive_excel import _path
            current_path = _path(document_id)
            current = None
            if not document.get("is_deleted") and current_path.is_file():
                current = await asyncio.to_thread(current_path.read_bytes)
            grid = await asyncio.to_thread(_excel_history_grid, workbook_bytes, current)
            preview_text, truncated = "", grid["truncated"]
        else:
            preview_text, truncated = _drive_version_preview_text(saved_document, saved_sheets, workbook_bytes)
    except HTTPException:
        raise
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        raise HTTPException(status_code=500, detail="저장된 버전 내용을 읽지 못했습니다.") from exc
    except Exception as exc:
        logging.exception("Unable to preview drive document version %s", version_id)
        raise HTTPException(status_code=500, detail="버전 미리보기를 만들지 못했습니다.") from exc

    matches_current = False
    if grid is not None:
        if current is not None:
            matches_current = await asyncio.to_thread(
                lambda: _drive_version_content_hash(document, [], [], current)
                == _drive_version_content_hash(saved_document, [], [], workbook_bytes)
            )
    elif not document.get("is_deleted"):
        matches_current = await _drive_version_matches_current(
            document_id, document, saved_document, saved_sheets, saved_images, workbook_bytes,
        )
    return {
        "version_number": version.get("version_number"),
        "kind": saved_document.get("kind", ""),
        "title": saved_document.get("title", ""),
        "doc_type": saved_document.get("doc_type", "none"),
        "tags": saved_document.get("tags") or [],
        "content_preview": preview_text,
        "excel_grid": grid,
        "truncated": truncated,
        "file_name": saved_document.get("file_name"),
        "file_size": saved_document.get("file_size"),
        "matches_current": matches_current,
    }


@router.post("/documents/{document_id}/duplicate", status_code=201)
async def duplicate_document(document_id: str, current_user: UserPublic = Depends(get_current_user)):
    """Copy the saved document and its backing data into a private document."""
    source = await get_accessible_drive_document(document_id, current_user)
    user_id = str(current_user.id)
    new_id = ObjectId()
    new_document_id = str(new_id)
    now = datetime.now(timezone.utc)
    duplicate = {
        "_id": new_id,
        "kind": source["kind"],
        "title": f"{source['title'][:193]} - 복사본" if len(source["title"]) > 193 else f"{source['title']} - 복사본",
        "content": source.get("content", ""),
        "doc_type": source.get("doc_type", "none"),
        "owner_id": user_id,
        "owner_name": current_user.full_name or current_user.email,
        "is_shared": False,
        "editor_ids": [],
        "editor_names": {},
        "tags": deepcopy(source.get("tags", [])),
        "parent_id": None,
        "folder_id": None,
        "version": 1,
        "created_at": now,
        "updated_at": now,
    }
    if source.get("search_text"):
        duplicate["search_text"] = source["search_text"]
    if source["kind"] == "archive":
        duplicate["file_name"] = source["file_name"]
        duplicate["file_size"] = source["file_size"]

    db = MongoClientManager.get_db()
    copied_excel = False
    try:
        if source["kind"] == "archive":
            source_path = _archive_path(document_id)
            if not source_path.is_file():
                raise HTTPException(status_code=404, detail="저장된 파일을 찾을 수 없습니다.")
            target_path = _archive_path(new_document_id)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(copyfile, source_path, target_path)
        elif source["kind"] == "excel":
            from app.routers.drive_excel import _path
            from shutil import copyfile
            source_path = _path(document_id)
            if source_path.exists():
                target_path = _path(new_document_id)
                target_path.parent.mkdir(parents=True, exist_ok=True)
                await asyncio.to_thread(copyfile, source_path, target_path)
                copied_excel = True
        elif source["kind"] == "spreadsheet":
            sheets = deepcopy(await db["drive_sheets"].find({"document_id": document_id}).to_list(length=None))
            images = deepcopy(await db["drive_sheet_images"].find({"document_id": document_id}).to_list(length=None))
            image_ids = {image["_id"]: uuid4().hex for image in images}
            for image in images:
                image["_id"] = image_ids[image["_id"]]
                image["document_id"] = new_document_id
                image["sheet_id"] = f"{new_document_id}:{image['tab']}"
            if images:
                await db["drive_sheet_images"].insert_many(images)
            for sheet in sheets:
                sheet["_id"] = f"{new_document_id}:{sheet['tab']}"
                sheet["document_id"] = new_document_id
                for cell in sheet.get("cells", {}).values():
                    if cell.get("image") in image_ids:
                        cell["image"] = image_ids[cell["image"]]
            if sheets:
                await db["drive_sheets"].insert_many(sheets)
        await _collection().insert_one(duplicate)
        await record_drive_document_history(
            new_document_id, duplicate["title"], "복제",
            actor_id=user_id, actor_name=current_user.full_name or current_user.email,
            owner_id=user_id, details={
                "source_document_id": document_id,
                "source_document_title": source.get("title", ""),
            }, version=1,
        )
        await record_drive_document_history(
            document_id, source.get("title", ""), "복제됨",
            actor_id=user_id, actor_name=current_user.full_name or current_user.email,
            owner_id=source.get("owner_id", user_id), details={
                "copy_document_id": new_document_id,
                "copy_document_title": duplicate["title"],
            }, version=source.get("version", 1),
        )
    except Exception:
        await _collection().delete_one({"_id": new_id})
        await _history_collection().delete_many({"document_id": new_document_id})
        await db["drive_sheets"].delete_many({"document_id": new_document_id})
        await db["drive_sheet_images"].delete_many({"document_id": new_document_id})
        if copied_excel:
            from app.routers.drive_excel import remove_excel_file
            await asyncio.to_thread(remove_excel_file, new_document_id)
        if source["kind"] == "archive":
            _archive_path(new_document_id).unlink(missing_ok=True)
        raise
    return _to_out(duplicate)


@router.put("/documents/{document_id}")
async def update_document(document_id: str, payload: DriveDocumentInput, current_user: UserPublic = Depends(get_current_user)):
    col = _collection()
    doc_oid = parse_oid(document_id, "잘못된 문서 ID입니다.")
    user_id = str(current_user.id)
    doc = await col.find_one({"_id": doc_oid, **_visible_query(user_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    if doc["kind"] != payload.kind:
        raise HTTPException(status_code=400, detail="문서 유형을 변경할 수 없습니다.")
    if payload.expected_version != doc.get("version", 1):
        raise HTTPException(status_code=409, detail="다른 사용자가 먼저 수정했습니다. 새로고침 후 다시 시도해 주세요.")
    is_owner = doc["owner_id"] == user_id
    old_doc_type = doc.get("doc_type", "none")
    if not is_owner and payload.doc_type != old_doc_type:
        raise HTTPException(status_code=403, detail="문서 유형은 작성자만 변경할 수 있습니다.")
    doc_type = (
        await _configured_drive_doc_type(payload.doc_type, allow_inactive=payload.doc_type == old_doc_type)
        if is_owner and payload.kind == "post" else old_doc_type
    )
    if payload.kind != "post" and payload.doc_type != "none":
        raise HTTPException(status_code=400, detail="문서 유형은 게시물에서만 지정할 수 있습니다.")
    if not is_owner and (payload.is_shared != doc.get("is_shared", False) or payload.editor_ids != doc.get("editor_ids", [])):
        raise HTTPException(status_code=403, detail="공유 설정은 작성자만 변경할 수 있습니다.")
    if not is_owner and payload.parent_id != doc.get("parent_id"):
        raise HTTPException(status_code=403, detail="상위 문서는 작성자만 변경할 수 있습니다.")
    if not is_owner and payload.folder_id != doc.get("folder_id"):
        raise HTTPException(status_code=403, detail="폴더 위치는 작성자만 변경할 수 있습니다.")
    if not payload.is_shared and payload.editor_ids:
        raise HTTPException(status_code=400, detail="공유를 끄면 편집자를 제거해 주세요.")
    editor_names = await _validated_editors(payload.editor_ids, user_id) if is_owner and payload.is_shared else doc.get("editor_names", {})
    if is_owner:
        await _validate_document_folder(payload.folder_id, payload.is_shared, user_id)
        await _validate_parent(payload.parent_id, user_id, payload.is_shared, document_id)
        if not payload.is_shared:
            children = _collection().find({"parent_id": document_id, "owner_id": user_id, "is_shared": True})
            async for child in children:
                raise HTTPException(status_code=409, detail="하위에 공유 문서가 있어 상위 문서를 비공개로 바꿀 수 없습니다.")
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="제목을 입력해 주세요.")
    await ensure_drive_document_version_baseline(
        document_id, doc, actor_id=user_id,
        actor_name=current_user.full_name or current_user.email,
    )
    updated = await col.find_one_and_update(
        {"_id": doc_oid, "version": doc.get("version", 1), **_visible_query(user_id)},
        {"$set": {
            "title": title, "content": payload.content,
            "doc_type": doc_type,
            "is_shared": payload.is_shared if is_owner else doc.get("is_shared", False),
            "editor_ids": payload.editor_ids if is_owner else doc.get("editor_ids", []),
            "editor_names": editor_names, "updated_at": datetime.now(timezone.utc),
            "tags": _normalize_tags(payload.tags),
            "parent_id": payload.parent_id if is_owner else doc.get("parent_id"),
            "folder_id": payload.folder_id if is_owner else doc.get("folder_id"),
        }, "$inc": {"version": 1}},
        return_document=True,
    )
    if not updated:
        raise HTTPException(status_code=409, detail="다른 사용자가 먼저 수정했습니다. 새로고침 후 다시 시도해 주세요.")
    changed_fields = []
    for field, label, new_value in (
        ("title", "제목", title),
        ("content", "내용", payload.content),
        ("doc_type", "문서 유형", doc_type),
        ("is_shared", "공유 설정", payload.is_shared if is_owner else doc.get("is_shared", False)),
        ("editor_ids", "함께 수정할 사람", payload.editor_ids if is_owner else doc.get("editor_ids", [])),
        ("tags", "태그", _normalize_tags(payload.tags)),
        ("parent_id", "상위 문서", payload.parent_id if is_owner else doc.get("parent_id")),
        ("folder_id", "폴더", payload.folder_id if is_owner else doc.get("folder_id")),
    ):
        if doc.get(field) != new_value:
            changed_fields.append(label)
    await record_drive_document_history(
        document_id, title, "수정", actor_id=user_id,
        actor_name=current_user.full_name or current_user.email,
        owner_id=doc.get("owner_id", user_id), details={"changed_fields": changed_fields},
        version=updated.get("version", doc.get("version", 1)), capture_version=True,
    )
    return _to_out(updated)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: str, current_user: UserPublic = Depends(get_current_user)):
    await _delete_document(
        document_id,
        deleted_by=current_user.full_name or current_user.email,
        user_id=str(current_user.id),
        is_admin=current_user.is_admin,
    )
