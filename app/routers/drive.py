"""Personal and explicitly shared documents in the shared drive."""

import asyncio
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.db.mongo import MongoClientManager
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.utils.board_document_types import BOARD_DOCUMENT_TYPE_DEFAULTS
from app.utils.mongo import oid as parse_oid

router = APIRouter()
MAX_DRIVE_TAGS = 50


class DriveDocumentInput(BaseModel):
    kind: Literal["post", "mindmap", "diagram", "spreadsheet", "excel"]
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=200000)
    doc_type: str = Field(default="none", max_length=80)
    is_shared: bool = False
    editor_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list, max_length=MAX_DRIVE_TAGS)
    parent_id: str | None = None
    expected_version: int | None = None


class DrivePostPresetInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    title: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=100000)
    tags: list[str] = Field(default_factory=list, max_length=MAX_DRIVE_TAGS)
    doc_type: str = Field(default="none", max_length=80)


def _collection():
    return MongoClientManager.get_db()["drive_documents"]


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
    return {"$or": [{"owner_id": user_id}, {"is_shared": True, "editor_ids": user_id}]}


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
        "version": doc.get("version", 1),
        "created_at": doc["created_at"],
        "updated_at": doc["updated_at"],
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
                           editor_ids: list[str], document_id: str | None = None) -> None:
    if not parent_id:
        return
    if parent_id == document_id:
        raise HTTPException(status_code=400, detail="문서를 자신의 상위 문서로 지정할 수 없습니다.")
    parent = await _collection().find_one({
        "_id": parse_oid(parent_id, "잘못된 상위 문서 ID입니다."), "owner_id": owner_id,
    })
    if not parent:
        raise HTTPException(status_code=400, detail="상위 문서를 찾을 수 없습니다.")
    if is_shared and (not parent.get("is_shared") or not set(editor_ids).issubset(parent.get("editor_ids", []))):
        raise HTTPException(status_code=400, detail="공유 문서의 상위 문서는 편집자 모두에게 공유되어야 합니다.")
    seen = {document_id}
    cursor = parent
    while cursor.get("parent_id"):
        ancestor_id = cursor["parent_id"]
        if ancestor_id in seen:
            raise HTTPException(status_code=400, detail="상위 문서가 순환 연결됩니다.")
        seen.add(ancestor_id)
        cursor = await _collection().find_one({"_id": parse_oid(ancestor_id), "owner_id": owner_id})
        if not cursor:
            break


@router.get("/documents")
async def list_documents(current_user: UserPublic = Depends(get_current_user)):
    query = _visible_query(str(current_user.id))
    docs = [doc async for doc in _collection().find(query).sort("updated_at", -1)]
    spreadsheet_ids = [str(doc["_id"]) for doc in docs if doc.get("kind") == "spreadsheet"]
    if spreadsheet_ids:
        sheet_docs = await MongoClientManager.get_db()["drive_sheets"].find(
            {"document_id": {"$in": spreadsheet_ids}}, {"document_id": 1, "cells": 1},
        ).to_list(length=None)
        search_by_document: dict[str, list[str]] = {}
        for sheet in sheet_docs:
            text = " ".join(
                str(cell.get("value", "")) for cell in sheet.get("cells", {}).values()
                if isinstance(cell, dict) and cell.get("value")
            )
            if text:
                search_by_document.setdefault(sheet["document_id"], []).append(text)
        for doc in docs:
            if doc.get("kind") == "spreadsheet":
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
    owner_id = str(current_user.id)
    doc_type = await _configured_drive_doc_type(payload.doc_type) if payload.kind == "post" else "none"
    if payload.kind != "post" and payload.doc_type != "none":
        raise HTTPException(status_code=400, detail="문서 유형은 게시물에서만 지정할 수 있습니다.")
    if not payload.is_shared and payload.editor_ids:
        raise HTTPException(status_code=400, detail="공유를 켠 뒤 편집자를 선택해 주세요.")
    editor_names = await _validated_editors(payload.editor_ids, owner_id) if payload.is_shared else {}
    await _validate_parent(payload.parent_id, owner_id, payload.is_shared, payload.editor_ids)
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
    return _to_out(doc)


@router.get("/documents/{document_id}")
async def get_document(document_id: str, current_user: UserPublic = Depends(get_current_user)):
    doc = await _collection().find_one({
        "_id": parse_oid(document_id, "잘못된 문서 ID입니다."),
        **_visible_query(str(current_user.id)),
    })
    if not doc:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    return _to_out(doc)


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
    if not payload.is_shared and payload.editor_ids:
        raise HTTPException(status_code=400, detail="공유를 끄면 편집자를 제거해 주세요.")
    editor_names = await _validated_editors(payload.editor_ids, user_id) if is_owner and payload.is_shared else doc.get("editor_names", {})
    if is_owner:
        await _validate_parent(payload.parent_id, user_id, payload.is_shared, payload.editor_ids, document_id)
        if not payload.is_shared or set(doc.get("editor_ids", [])) - set(payload.editor_ids):
            children = _collection().find({"parent_id": document_id, "owner_id": user_id, "is_shared": True})
            async for child in children:
                if not payload.is_shared or not set(child.get("editor_ids", [])).issubset(payload.editor_ids):
                    raise HTTPException(status_code=409, detail="하위 공유 문서의 편집자가 상위 문서를 볼 수 있어야 합니다.")
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="제목을 입력해 주세요.")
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
        }, "$inc": {"version": 1}},
        return_document=True,
    )
    if not updated:
        raise HTTPException(status_code=409, detail="다른 사용자가 먼저 수정했습니다. 새로고침 후 다시 시도해 주세요.")
    return _to_out(updated)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: str, current_user: UserPublic = Depends(get_current_user)):
    if await _collection().find_one({"parent_id": document_id, "owner_id": str(current_user.id)}):
        raise HTTPException(status_code=409, detail="하위 문서가 있어 삭제할 수 없습니다. 하위 문서를 먼저 이동해 주세요.")
    result = await _collection().delete_one({
        "_id": parse_oid(document_id, "잘못된 문서 ID입니다."),
        "owner_id": str(current_user.id),
    })
    if not result.deleted_count:
        raise HTTPException(status_code=404, detail="작성한 문서를 찾을 수 없습니다.")
    await MongoClientManager.get_db()["drive_sheets"].delete_many({"document_id": document_id})
    await MongoClientManager.get_db()["drive_sheet_images"].delete_many({"document_id": document_id})
    await MongoClientManager.get_db()["drive_sheet_presence"].delete_many({"document_id": document_id})
    from app.routers.drive_excel import remove_excel_file
    remove_excel_file(document_id)
