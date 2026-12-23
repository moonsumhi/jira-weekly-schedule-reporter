"""ONLYOFFICE XLSX documents stored with Shared Drive permissions."""

import asyncio
import csv
import hashlib
import os
from zipfile import BadZipFile, ZipFile
from datetime import datetime, timedelta, timezone
from io import BytesIO, StringIO
from pathlib import Path
from urllib.parse import urlparse

import httpx
import jwt
from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from openpyxl import Workbook, load_workbook

from app.db.mongo import MongoClientManager
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.routers.drive import (
    capture_drive_document_version_if_changed,
    ensure_drive_document_version_baseline,
    get_accessible_drive_document,
    record_drive_document_history,
)
from app.utils.mongo import oid as parse_oid

router = APIRouter()
STORAGE = Path(os.getenv("DRIVE_EXCEL_DIR", "/app/uploads/drive-office"))
PUBLIC_URL = os.getenv("DRIVE_ONLYOFFICE_PUBLIC_URL", "http://127.0.0.1:9004").rstrip("/")
BACKEND_URL = os.getenv("DRIVE_ONLYOFFICE_BACKEND_URL", "http://backend:8000").rstrip("/")
OFFICE_URL = os.getenv("DRIVE_ONLYOFFICE_INTERNAL_URL", "http://drive-onlyoffice").rstrip("/")
MAX_XLSX_BYTES = 32 * 1024 * 1024
MAX_XLSX_UNPACKED_BYTES = 256 * 1024 * 1024
MAX_XLSX_ZIP_ENTRIES = 10000
MAX_IMPORT_ROWS = 5000
MAX_IMPORT_COLUMNS = 100
MAX_IMPORT_CELLS = 100000
MAX_EXCEL_CELL_CHARS = 32767
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _secret() -> str:
    value = os.getenv("ONLYOFFICE_JWT_SECRET", "")
    if len(value) < 32:
        raise HTTPException(status_code=503, detail="엑셀 편집기 설정이 완료되지 않았습니다.")
    return value


def _path(document_id: str) -> Path:
    parse_oid(document_id, "잘못된 문서 ID입니다.")
    return STORAGE / f"{document_id}.xlsx"


def remove_excel_file(document_id: str) -> None:
    _path(document_id).unlink(missing_ok=True)


def _initial_workbook() -> bytes:
    stream = BytesIO()
    Workbook().save(stream)
    return stream.getvalue()


async def _excel_document(document_id: str, user: UserPublic) -> dict:
    doc = await get_accessible_drive_document(document_id, user)
    if doc.get("kind") != "excel":
        raise HTTPException(status_code=404, detail="엑셀 문서를 찾을 수 없습니다.")
    return doc


def _can_edit(doc: dict, user: UserPublic) -> bool:
    user_id = str(user.id)
    return doc.get("owner_id") == user_id or (
        doc.get("is_shared", False) and user_id in {str(item) for item in doc.get("editor_ids", [])}
    )


@router.get("/documents/{document_id}/excel/config")
async def excel_config(document_id: str, view_only: bool = False,
                       user: UserPublic = Depends(get_current_user)):
    secret = _secret()
    doc = await _excel_document(document_id, user)
    path = _path(document_id)
    STORAGE.mkdir(parents=True, exist_ok=True)
    workbook_created = False
    if not path.exists():
        try:
            with path.open("xb") as handle:
                handle.write(_initial_workbook())
                workbook_created = True
        except FileExistsError:
            pass
    revision = path.stat().st_mtime_ns
    document_key = hashlib.sha256(f"drive:{document_id}:{revision}".encode()).hexdigest()[:32]
    now = datetime.now(timezone.utc)
    read_token = jwt.encode({"scope": "read", "document": document_id,
                             "exp": now + timedelta(hours=12)}, secret, algorithm="HS256")
    callback_token = jwt.encode({"scope": "callback", "document": document_id,
                                 "actor_id": str(user.id),
                                 "actor_name": user.full_name or user.email,
                                 "exp": now + timedelta(days=7)}, secret, algorithm="HS256")
    editable = _can_edit(doc, user) and not view_only
    if workbook_created and editable:
        await record_drive_document_history(
            document_id, doc.get("title", ""), "엑셀 초기 버전 저장",
            actor_id=str(user.id), actor_name=user.full_name or user.email,
            owner_id=doc.get("owner_id", str(user.id)), capture_version=True,
        )
    config = {
        "document": {
            "fileType": "xlsx", "key": document_key,
            "title": f"{str(doc.get('title') or '엑셀')[:100]}.xlsx",
            "url": f"{BACKEND_URL}/drive/documents/{document_id}/excel/file?token={read_token}",
            "permissions": {"edit": editable, "download": True},
        },
        "documentType": "cell",
        "editorConfig": {
            "callbackUrl": f"{BACKEND_URL}/drive/documents/{document_id}/excel/callback?token={callback_token}",
            "mode": "edit" if editable else "view", "lang": "ko",
            "user": {"id": str(user.id), "name": user.full_name or user.email},
        },
        "type": "desktop",
    }
    config["token"] = jwt.encode(config, secret, algorithm="HS256")
    return {"script_url": f"{PUBLIC_URL}/web-apps/apps/api/documents/api.js", "config": config,
            "editable": editable}


def _decode_token(token: str, scope: str, document_id: str) -> dict:
    try:
        claims = jwt.decode(token, _secret(), algorithms=["HS256"])
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=403, detail="문서 접근 토큰이 유효하지 않습니다.") from exc
    if claims.get("scope") != scope or claims.get("document") != document_id:
        raise HTTPException(status_code=403, detail="문서 접근 권한이 없습니다.")
    return claims


def _callback_cache_path(callback_url: str) -> str | None:
    """Normalize trusted Document Server URLs to an internal cache path."""
    parsed = urlparse(callback_url)
    if parsed.scheme != "http":
        return None

    internal_host = (parsed.hostname == "drive-onlyoffice" and parsed.port in (None, 80)) or (
        parsed.hostname in {"127.0.0.1", "localhost"} and parsed.port == 9004
    )
    if internal_host and parsed.path.startswith("/cache/files/"):
        return parsed.path

    public = urlparse(PUBLIC_URL)
    same_public_origin = (
        parsed.scheme == public.scheme == "http"
        and parsed.hostname == public.hostname
        and parsed.port == public.port
    )
    if not same_public_origin:
        return None

    prefix = public.path.rstrip("/")
    public_path_prefix = f"{prefix}/cache/files/" if prefix else "/cache/files/"
    if not parsed.path.startswith(public_path_prefix):
        return None
    return parsed.path[len(prefix):] if prefix else parsed.path


@router.get("/documents/{document_id}/excel/file")
async def excel_file(document_id: str, token: str):
    _decode_token(token, "read", document_id)
    doc = await MongoClientManager.get_db()["drive_documents"].find_one({"_id": parse_oid(document_id)})
    if not doc or doc.get("kind") != "excel":
        raise HTTPException(status_code=404, detail="엑셀 문서를 찾을 수 없습니다.")
    path = _path(document_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="엑셀 파일을 찾을 수 없습니다.")
    return FileResponse(path, media_type=XLSX_TYPE,
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/documents/{document_id}/excel/upload")
async def upload_excel(document_id: str, file: UploadFile = File(...),
                       user: UserPublic = Depends(get_current_user)):
    doc = await _excel_document(document_id, user)
    if doc.get("owner_id") != str(user.id):
        raise HTTPException(status_code=403, detail="엑셀 파일을 업로드할 권한이 없습니다.")
    extension = Path(file.filename or "").suffix.lower()
    if extension not in {".xlsx", ".csv"}:
        raise HTTPException(status_code=400, detail="XLSX 또는 CSV 파일만 업로드할 수 있습니다.")

    content = await file.read(MAX_XLSX_BYTES + 1)
    if len(content) > MAX_XLSX_BYTES:
        raise HTTPException(status_code=413, detail="엑셀 및 CSV 파일은 32MB 이하만 업로드할 수 있습니다.")
    if extension == ".csv":
        try:
            content = await asyncio.to_thread(_csv_to_xlsx, content)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif not content.startswith(b"PK\x03\x04"):
        raise HTTPException(status_code=400, detail="올바른 XLSX 파일이 아닙니다.")
    try:
        search_text = await asyncio.to_thread(_workbook_search_text, content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="엑셀 파일을 읽을 수 없습니다.") from exc

    path = _path(document_id)
    STORAGE.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(content)
    await ensure_drive_document_version_baseline(
        document_id, doc, actor_id=str(user.id), actor_name=user.full_name or user.email,
    )
    temporary.replace(path)
    await MongoClientManager.get_db()["drive_documents"].update_one(
        {"_id": doc["_id"], "kind": "excel", "owner_id": str(user.id)},
        {"$set": {"search_text": search_text, "search_indexed": True,
                  "updated_at": datetime.now(timezone.utc)}},
    )
    await record_drive_document_history(
        document_id, doc.get("title", ""), "엑셀 파일 가져오기",
        actor_id=str(user.id), actor_name=user.full_name or user.email,
        owner_id=doc.get("owner_id", str(user.id)),
        details={"file_name": Path(file.filename or "").name}, capture_version=True,
    )
    return {"uploaded": True}


def _csv_to_xlsx(content: bytes) -> bytes:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("cp949")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV 인코딩을 읽을 수 없습니다. UTF-8 또는 CP949 파일을 사용해 주세요.") from exc

    workbook = Workbook()
    sheet = workbook.active
    cells = 0
    try:
        for row_number, row in enumerate(csv.reader(StringIO(text, newline=""), strict=True), start=1):
            if row_number > MAX_IMPORT_ROWS:
                raise ValueError(f"CSV는 최대 {MAX_IMPORT_ROWS:,}행까지 엑셀로 변환할 수 있습니다.")
            if len(row) > MAX_IMPORT_COLUMNS:
                raise ValueError(f"CSV는 최대 {MAX_IMPORT_COLUMNS}열까지 엑셀로 변환할 수 있습니다.")
            cells += len(row)
            if cells > MAX_IMPORT_CELLS:
                raise ValueError(f"CSV는 최대 {MAX_IMPORT_CELLS:,}개 셀까지 엑셀로 변환할 수 있습니다.")
            for column_number, value in enumerate(row, start=1):
                if len(value) > MAX_EXCEL_CELL_CHARS:
                    raise ValueError(f"CSV 셀 내용은 최대 {MAX_EXCEL_CELL_CHARS:,}자까지 지원합니다.")
                if any(ord(char) < 32 and char not in "\t\n\r" for char in value):
                    raise ValueError("CSV에 엑셀에서 지원하지 않는 제어 문자가 포함되어 있습니다.")
                cell = sheet.cell(row=row_number, column=column_number, value=value)
                # CSV is untrusted input; keep formula-looking values as literal text.
                cell.data_type = "s"
    except csv.Error as exc:
        raise ValueError("CSV 형식이 올바르지 않거나 셀 값이 너무 큽니다.") from exc

    stream = BytesIO()
    workbook.save(stream)
    workbook.close()
    return stream.getvalue()


def _validate_workbook_archive(content: bytes) -> None:
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if (len(entries) > MAX_XLSX_ZIP_ENTRIES
                    or sum(entry.file_size for entry in entries) > MAX_XLSX_UNPACKED_BYTES
                    or "[Content_Types].xml" not in archive.namelist()
                    or "xl/workbook.xml" not in archive.namelist()):
                raise ValueError("Invalid or oversized XLSX archive")
    except BadZipFile as exc:
        raise ValueError("Invalid XLSX archive") from exc


def _thumbnail_rows(path: Path) -> list[list[str]]:
    if not path.exists() or path.stat().st_size > MAX_XLSX_BYTES:
        return []
    content = path.read_bytes()
    _validate_workbook_archive(content)
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
    try:
        sheet = next((s for s in workbook.worksheets if s.sheet_state == "visible"), None)
        if sheet is None:
            return []
        return [
            ["" if value is None else str(value)[:80] for value in row]
            for row in sheet.iter_rows(max_row=7, max_col=4, values_only=True)
        ]
    finally:
        workbook.close()


_thumbnail_workers = asyncio.Semaphore(2)


@router.get("/documents/{document_id}/excel/thumbnail")
async def excel_thumbnail(document_id: str, user: UserPublic = Depends(get_current_user)):
    await _excel_document(document_id, user)
    async with _thumbnail_workers:
        try:
            return await asyncio.to_thread(_thumbnail_rows, _path(document_id))
        except Exception:
            return []


def _workbook_search_text(content: bytes) -> str:
    _validate_workbook_archive(content)
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=False)
    values: list[str] = []
    remaining = 100000
    visited = 0
    try:
        for sheet in workbook.worksheets:
            for row in sheet.iter_rows(max_row=min(sheet.max_row or 0, 5000),
                                       max_col=min(sheet.max_column or 0, 100)):
                for cell in row:
                    visited += 1
                    if visited > 100000:
                        return " ".join(values)[:100000]
                    value = cell.value
                    if value is None:
                        continue
                    part = str(value)[:remaining]
                    values.append(part)
                    remaining -= len(part) + 1
                    if remaining <= 0:
                        return " ".join(values)[:100000]
    finally:
        workbook.close()
    return " ".join(values)


@router.post("/documents/{document_id}/excel/callback")
async def excel_callback(document_id: str, request: Request, token: str,
                         authorization: str | None = Header(default=None)):
    callback_claims = _decode_token(token, "callback", document_id)
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=403, detail="문서 서버 서명이 필요합니다.")
    try:
        jwt.decode(authorization[7:], _secret(), algorithms=["HS256"],
                   options={"verify_aud": False})
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=403, detail="문서 서버 서명이 유효하지 않습니다.") from exc
    payload = await request.json()
    status = payload.get("status")
    if status not in (2, 6):
        return {"error": 0}
    doc = await MongoClientManager.get_db()["drive_documents"].find_one({"_id": parse_oid(document_id)})
    if not doc or doc.get("kind") != "excel":
        raise HTTPException(status_code=404, detail="엑셀 문서를 찾을 수 없습니다.")
    callback_url = payload.get("url", "")
    parsed = urlparse(callback_url)
    cache_path = _callback_cache_path(callback_url)
    if not cache_path:
        raise HTTPException(status_code=400, detail="문서 서버 주소가 유효하지 않습니다.")
    download_url = f"{OFFICE_URL}{cache_path}"
    if parsed.query:
        download_url += f"?{parsed.query}"
    async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
        result = await client.get(download_url)
        result.raise_for_status()
    content = result.content
    if len(content) > MAX_XLSX_BYTES or not content.startswith(b"PK\x03\x04"):
        raise HTTPException(status_code=400, detail="엑셀 파일이 32MB를 초과했거나 형식이 올바르지 않습니다.")
    try:
        search_text = await asyncio.to_thread(_workbook_search_text, content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="엑셀 파일을 읽을 수 없습니다.") from exc
    path = _path(document_id)
    try:
        previous_content = await asyncio.to_thread(path.read_bytes)
    except FileNotFoundError:
        previous_content = None
    content_changed = previous_content != content
    if content_changed:
        await ensure_drive_document_version_baseline(
            document_id, doc,
            actor_id=callback_claims.get("actor_id") or doc.get("owner_id", ""),
            actor_name=callback_claims.get("actor_name") or "엑셀 편집기",
        )
    STORAGE.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)
    saved_at = datetime.now(timezone.utc)
    set_fields = {
        "search_text": search_text,
        "search_indexed": True,
        "updated_at": saved_at,
    }
    if status == 2:
        set_fields.update({
            "last_saved_by": callback_claims.get("actor_name") or "엑셀 편집기",
            "last_saved_user_id": callback_claims.get("actor_id"),
            "last_saved_at": saved_at,
        })
    await MongoClientManager.get_db()["drive_documents"].update_one(
        {"_id": doc["_id"], "kind": "excel"},
        {"$set": set_fields},
    )
    if status == 2:
        version_snapshot = await capture_drive_document_version_if_changed(
            document_id,
            actor_id=callback_claims.get("actor_id"),
            actor_name=callback_claims.get("actor_name") or "엑셀 편집기",
        )
        if version_snapshot:
            await record_drive_document_history(
                document_id, doc.get("title", ""), "엑셀 저장",
                actor_id=callback_claims.get("actor_id"),
                actor_name=callback_claims.get("actor_name") or "엑셀 편집기",
                owner_id=doc.get("owner_id", ""), version_snapshot=version_snapshot,
            )
    return {"error": 0}
