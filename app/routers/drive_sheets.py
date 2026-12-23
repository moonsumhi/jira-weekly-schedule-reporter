"""Collaborative spreadsheet storage for Shared Drive documents."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from PIL import Image, UnidentifiedImageError

from app.db.mongo import MongoClientManager
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.routers.drive import (
    ensure_drive_document_version_baseline,
    get_accessible_drive_document,
    record_drive_document_history,
)

router = APIRouter()


class CellUpdate(BaseModel):
    value: str = Field(max_length=30000)
    expected_revision: int = Field(ge=0)


class BatchCellChange(CellUpdate):
    row: int = Field(ge=0, lt=200)
    column: int = Field(ge=0, lt=26)


class BatchCellUpdate(BaseModel):
    changes: list[BatchCellChange] = Field(min_length=1, max_length=5200)


class SheetResize(BaseModel):
    expected_version: int = Field(ge=0)


class PresenceUpdate(BaseModel):
    row: int = Field(ge=0, lt=200)
    column: int = Field(ge=0, lt=26)


def _sheet_id(document_id: str, tab: str) -> str:
    return f"{document_id}:{tab}"


def _presence_id(document_id: str, user_id: str, client_id: str, tab: str) -> str:
    try:
        UUID(client_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="잘못된 편집 세션입니다.") from exc
    return f"{document_id}:{tab}:{user_id}:{client_id}"


def _sheet_out(doc: dict | None) -> dict:
    doc = doc or {}
    return {
        "rows": doc.get("rows", 20),
        "columns": doc.get("columns", 8),
        "version": doc.get("version", 0),
        "cells": doc.get("cells", {}),
    }


async def _document(document_id: str, user: UserPublic, *, require_edit: bool = False) -> dict:
    doc = await get_accessible_drive_document(document_id, user, require_edit=require_edit)
    if doc.get("kind") != "spreadsheet":
        raise HTTPException(status_code=404, detail="스프레드시트 문서를 찾을 수 없습니다.")
    return doc


async def _record_sheet_history(
    document_id: str, user: UserPublic, action: str, details: dict | None = None,
) -> None:
    doc = await _document(document_id, user)
    await record_drive_document_history(
        document_id, doc.get("title", ""), action,
        actor_id=str(user.id), actor_name=user.full_name or user.email,
        owner_id=doc.get("owner_id", str(user.id)), details=details, capture_version=True,
    )


async def _get_tab(document_id: str, tab: str, user: UserPublic, *, require_edit: bool = False) -> str:
    document = await _document(document_id, user, require_edit=require_edit)
    if require_edit:
        await ensure_drive_document_version_baseline(
            document_id, document, actor_id=str(user.id),
            actor_name=user.full_name or user.email,
        )
    if tab == "main":
        return _sheet_id(document_id, tab)
    root = await MongoClientManager.get_db()["drive_sheets"].find_one(
        {"_id": _sheet_id(document_id, "main"), "document_id": document_id}, {"tabs": 1},
    )
    if not root or not any(item.get("id") == tab for item in root.get("tabs", [])):
        raise HTTPException(status_code=404, detail="시트를 찾을 수 없습니다.")
    return _sheet_id(document_id, tab)


def _base_sheet(document_id: str) -> dict:
    return {
        "document_id": document_id,
        "tab": "main", "rows": 20, "columns": 8, "version": 0,
        "cells": {}, "tabs": [{"id": "main", "name": "Sheet1"}],
    }


@router.get("/documents/{document_id}/sheet/tabs")
async def get_sheet_tabs(document_id: str, user: UserPublic = Depends(get_current_user)):
    await _document(document_id, user)
    root = await MongoClientManager.get_db()["drive_sheets"].find_one(
        {"_id": _sheet_id(document_id, "main"), "document_id": document_id}, {"tabs": 1},
    )
    return (root or {}).get("tabs") or [{"id": "main", "name": "Sheet1"}]


@router.post("/documents/{document_id}/sheet/tabs", status_code=201)
async def add_sheet_tab(document_id: str, user: UserPublic = Depends(get_current_user)):
    await _document(document_id, user, require_edit=True)
    collection = MongoClientManager.get_db()["drive_sheets"]
    await collection.update_one(
        {"_id": _sheet_id(document_id, "main")},
        {"$setOnInsert": _base_sheet(document_id)}, upsert=True,
    )
    root = await collection.find_one({"_id": _sheet_id(document_id, "main"), "document_id": document_id}, {"tabs": 1})
    tabs = (root or {}).get("tabs") or [{"id": "main", "name": "Sheet1"}]
    if len(tabs) >= 10:
        raise HTTPException(status_code=400, detail="시트는 최대 10개까지 추가할 수 있습니다.")
    used = {str(item.get("name", "")).upper() for item in tabs}
    number = 2
    while f"SHEET{number}" in used:
        number += 1
    tab = {"id": uuid4().hex[:12], "name": f"Sheet{number}"}
    result = await collection.update_one(
        {"_id": _sheet_id(document_id, "main"), "document_id": document_id, "tabs": tabs},
        {"$set": {"tabs": [*tabs, tab]}, "$inc": {"version": 1}},
    )
    if not result.modified_count:
        raise HTTPException(status_code=409, detail="시트 목록이 바뀌었습니다. 새로고침한 뒤 다시 시도해 주세요.")
    await collection.insert_one({
        "_id": _sheet_id(document_id, tab["id"]), "document_id": document_id,
        "tab": tab["id"], "rows": 20, "columns": 8, "version": 0, "cells": {},
    })
    await _record_sheet_history(document_id, user, "시트 추가", {"sheet_name": tab["name"]})
    return tab


@router.delete("/documents/{document_id}/sheet/tabs/{tab_id}")
async def delete_sheet_tab(
    document_id: str, tab_id: str, confirm_data: bool = False,
    user: UserPublic = Depends(get_current_user),
):
    await _document(document_id, user, require_edit=True)
    if tab_id == "main":
        raise HTTPException(status_code=400, detail="기본 시트는 삭제할 수 없습니다.")
    db = MongoClientManager.get_db()
    collection = db["drive_sheets"]
    root_id = _sheet_id(document_id, "main")
    root = await collection.find_one({"_id": root_id, "document_id": document_id}, {"tabs": 1})
    tabs = (root or {}).get("tabs") or []
    if not any(item.get("id") == tab_id for item in tabs):
        raise HTTPException(status_code=404, detail="시트를 찾을 수 없습니다.")
    target_id = _sheet_id(document_id, tab_id)
    sheet = await collection.find_one({"_id": target_id, "document_id": document_id})
    if not sheet:
        raise HTTPException(status_code=404, detail="시트를 찾을 수 없습니다.")
    has_data = any(cell.get("value") or cell.get("image") for cell in sheet.get("cells", {}).values())
    if not confirm_data and has_data:
        raise HTTPException(status_code=409, detail="시트에 데이터가 있습니다. 삭제하면 시트와 데이터가 모두 삭제됩니다.")
    remaining = [item for item in tabs if item.get("id") != tab_id]
    result = await collection.update_one(
        {"_id": root_id, "document_id": document_id, "tabs": tabs},
        {"$set": {"tabs": remaining}, "$inc": {"version": 1}},
    )
    if not result.modified_count:
        raise HTTPException(status_code=409, detail="시트 목록이 바뀌었습니다. 새로고침한 뒤 다시 시도해 주세요.")
    await collection.delete_one({"_id": target_id, "document_id": document_id})
    await db["drive_sheet_images"].delete_many({"document_id": document_id, "tab": tab_id})
    await db["drive_sheet_presence"].delete_many({"document_id": document_id, "tab": tab_id})
    await _record_sheet_history(document_id, user, "시트 삭제", {"sheet_name": next(
        (item.get("name", "") for item in tabs if item.get("id") == tab_id), "",
    )})
    return {"deleted": True}


@router.get("/documents/{document_id}/sheet")
async def get_sheet(document_id: str, tab: str = "main", user: UserPublic = Depends(get_current_user)):
    sheet_id = await _get_tab(document_id, tab, user)
    doc = await MongoClientManager.get_db()["drive_sheets"].find_one(
        {"_id": sheet_id, "document_id": document_id},
    )
    if tab != "main" and not doc:
        raise HTTPException(status_code=404, detail="시트를 찾을 수 없습니다.")
    return _sheet_out(doc)


@router.get("/documents/{document_id}/sheet/presence")
async def get_presence(document_id: str, tab: str = "main", user: UserPublic = Depends(get_current_user)):
    await _get_tab(document_id, tab, user)
    now = datetime.now(timezone.utc)
    cursor = MongoClientManager.get_db()["drive_sheet_presence"].find({
        "document_id": document_id, "tab": tab, "expires_at": {"$gt": now},
    })
    return [{
        "client_id": doc["client_id"], "row": doc["row"], "column": doc["column"],
        "user_name": doc["user_name"],
    } async for doc in cursor]


@router.put("/documents/{document_id}/sheet/presence/{client_id}")
async def update_presence(
    document_id: str, client_id: str, payload: PresenceUpdate, tab: str = "main",
    user: UserPublic = Depends(get_current_user),
):
    await _get_tab(document_id, tab, user, require_edit=True)
    now = datetime.now(timezone.utc)
    await MongoClientManager.get_db()["drive_sheet_presence"].update_one(
        {"_id": _presence_id(document_id, str(user.id), client_id, tab)},
        {"$set": {
            "document_id": document_id, "tab": tab, "client_id": client_id,
            "user_id": str(user.id), "user_name": user.full_name or user.email,
            "row": payload.row, "column": payload.column,
            "expires_at": now + timedelta(seconds=12),
        }}, upsert=True,
    )
    return {"ok": True}


@router.delete("/documents/{document_id}/sheet/presence/{client_id}")
async def clear_presence(
    document_id: str, client_id: str, row: int, column: int, tab: str = "main",
    user: UserPublic = Depends(get_current_user),
):
    await _get_tab(document_id, tab, user)
    await MongoClientManager.get_db()["drive_sheet_presence"].delete_one({
        "_id": _presence_id(document_id, str(user.id), client_id, tab),
        "row": row, "column": column,
    })
    return {"ok": True}


@router.post("/documents/{document_id}/sheet/cells/batch")
async def update_cells_batch(
    document_id: str, payload: BatchCellUpdate, tab: str = "main",
    user: UserPublic = Depends(get_current_user),
):
    sheet_id = await _get_tab(document_id, tab, user, require_edit=True)
    collection = MongoClientManager.get_db()["drive_sheets"]
    sheet = await collection.find_one({"_id": sheet_id, "document_id": document_id}, {"rows": 1, "columns": 1, "cells": 1})
    if not sheet:
        raise HTTPException(status_code=404, detail="시트를 찾을 수 없습니다.")
    condition: dict = {"_id": sheet_id, "document_id": document_id}
    updates = {}
    seen = set()
    edited_at = datetime.now(timezone.utc).isoformat()
    for change in payload.changes:
        key = (change.row, change.column)
        if key in seen or change.row >= sheet["rows"] or change.column >= sheet["columns"]:
            raise HTTPException(status_code=400, detail="셀 범위 또는 중복된 셀을 확인해 주세요.")
        seen.add(key)
        field = f"cells.{change.row}:{change.column}"
        condition[f"{field}.revision"] = change.expected_revision if change.expected_revision else {"$exists": False}
        updates[field] = {
            "value": change.value, "revision": change.expected_revision + 1,
            "edited_by": str(user.id), "edited_at": edited_at,
        }
    result = await collection.update_one(condition, {"$set": updates, "$inc": {"version": 1}})
    if not result.modified_count:
        raise HTTPException(status_code=409, detail="다른 사용자가 선택한 셀을 수정했습니다. 새로고침해 주세요.")
    old_images = [sheet.get("cells", {}).get(f"{row}:{column}", {}).get("image") for row, column in seen]
    await MongoClientManager.get_db()["drive_sheet_images"].delete_many({
        "_id": {"$in": [image_id for image_id in old_images if image_id]}, "document_id": document_id,
    })
    await _record_sheet_history(document_id, user, "스프레드시트 수정", {"changed_cells": len(updates), "sheet": tab})
    return {"updated": len(updates)}


@router.put("/documents/{document_id}/sheet/cells/{row}/{column}")
async def update_cell(
    document_id: str, row: int, column: int, payload: CellUpdate, tab: str = "main",
    user: UserPublic = Depends(get_current_user),
):
    sheet_id = await _get_tab(document_id, tab, user, require_edit=True)
    if not 0 <= row < 200 or not 0 <= column < 26:
        raise HTTPException(status_code=400, detail="셀 범위를 벗어났습니다.")
    collection = MongoClientManager.get_db()["drive_sheets"]
    if tab == "main":
        await collection.update_one(
            {"_id": sheet_id}, {"$setOnInsert": _base_sheet(document_id)}, upsert=True,
        )
    sheet = await collection.find_one({"_id": sheet_id, "document_id": document_id}, {"rows": 1, "columns": 1, "cells": 1})
    if not sheet or row >= sheet["rows"] or column >= sheet["columns"]:
        raise HTTPException(status_code=400, detail="셀 범위를 벗어났습니다.")
    key = f"{row}:{column}"
    field = f"cells.{key}"
    revision_field = f"{field}.revision"
    condition = {revision_field: payload.expected_revision} if payload.expected_revision else {revision_field: {"$exists": False}}
    result = await collection.update_one(
        {"_id": sheet_id, "document_id": document_id, **condition},
        {"$set": {field: {
            "value": payload.value, "revision": payload.expected_revision + 1,
            "edited_by": str(user.id), "edited_at": datetime.now(timezone.utc).isoformat(),
        }}, "$inc": {"version": 1}},
    )
    if not result.modified_count:
        raise HTTPException(status_code=409, detail="다른 사용자가 이 셀을 수정했습니다. 값을 확인해 주세요.")
    old_image = sheet.get("cells", {}).get(key, {}).get("image")
    if old_image:
        await MongoClientManager.get_db()["drive_sheet_images"].delete_one({"_id": old_image, "document_id": document_id})
    await _record_sheet_history(document_id, user, "스프레드시트 수정", {"changed_cells": 1, "sheet": tab})
    return {"revision": payload.expected_revision + 1}


@router.post("/documents/{document_id}/sheet/cells/{row}/{column}/image")
async def upload_cell_image(
    document_id: str, row: int, column: int, file: UploadFile = File(...),
    expected_revision: int = Form(ge=0), tab: str = "main",
    user: UserPublic = Depends(get_current_user),
):
    sheet_id = await _get_tab(document_id, tab, user, require_edit=True)
    if not 0 <= row < 200 or not 0 <= column < 26:
        raise HTTPException(status_code=400, detail="셀 범위가 올바르지 않습니다.")
    max_image_bytes = 16_000_000
    content = await file.read(max_image_bytes + 1)
    if len(content) > max_image_bytes:
        raise HTTPException(status_code=400, detail="이미지가 16MB를 초과해 첨부할 수 없습니다.")
    if not content:
        raise HTTPException(status_code=400, detail="이미지 파일이 비어 있습니다.")
    if file.content_type == "image/png" and content.startswith(b"\x89PNG\r\n\x1a\n"):
        media_type = "image/png"
    elif file.content_type == "image/jpeg" and content.startswith(b"\xff\xd8\xff"):
        media_type = "image/jpeg"
    else:
        raise HTTPException(status_code=400, detail="PNG 또는 JPG 이미지만 붙여넣을 수 있습니다.")
    try:
        with Image.open(BytesIO(content)) as picture:
            expected_format = "PNG" if media_type == "image/png" else "JPEG"
            if picture.format != expected_format or picture.width > 10000 or picture.height > 10000:
                raise ValueError("이미지 형식 또는 크기가 올바르지 않습니다.")
            picture.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="올바른 PNG 또는 JPG 이미지를 붙여 넣어 주세요.") from exc
    db = MongoClientManager.get_db()
    sheets = db["drive_sheets"]
    if tab == "main":
        await sheets.update_one({"_id": sheet_id}, {"$setOnInsert": _base_sheet(document_id)}, upsert=True)
    sheet = await sheets.find_one({"_id": sheet_id, "document_id": document_id}, {"rows": 1, "columns": 1, "cells": 1})
    if not sheet or row >= sheet["rows"] or column >= sheet["columns"]:
        raise HTTPException(status_code=400, detail="셀 범위가 올바르지 않습니다.")
    key = f"{row}:{column}"
    existing = sheet.get("cells", {}).get(key, {})
    image_id = uuid4().hex
    await db["drive_sheet_images"].insert_one({
        "_id": image_id, "document_id": document_id, "sheet_id": sheet_id,
        "tab": tab, "content": content, "content_type": media_type, "size": len(content),
    })
    field = f"cells.{key}"
    revision_field = f"{field}.revision"
    condition = {revision_field: expected_revision} if expected_revision else {revision_field: {"$exists": False}}
    result = await sheets.update_one(
        {"_id": sheet_id, "document_id": document_id, **condition},
        {"$set": {field: {
            "value": "", "image": image_id, "revision": expected_revision + 1,
            "edited_by": str(user.id), "edited_at": datetime.now(timezone.utc).isoformat(),
        }}, "$inc": {"version": 1}},
    )
    if not result.modified_count:
        await db["drive_sheet_images"].delete_one({"_id": image_id})
        raise HTTPException(status_code=409, detail="다른 사용자가 셀을 수정했습니다. 새로고침 후 다시 시도해 주세요.")
    if existing.get("image"):
        await db["drive_sheet_images"].delete_one({"_id": existing["image"], "document_id": document_id})
    await _record_sheet_history(document_id, user, "시트 이미지 추가", {"sheet": tab, "cell": key})
    return {"image": image_id, "revision": expected_revision + 1}


@router.get("/documents/{document_id}/sheet/images/{image_id}")
async def get_cell_image(
    document_id: str, image_id: str, tab: str = "main",
    user: UserPublic = Depends(get_current_user),
):
    sheet_id = await _get_tab(document_id, tab, user)
    image = await MongoClientManager.get_db()["drive_sheet_images"].find_one({
        "_id": image_id, "document_id": document_id, "sheet_id": sheet_id,
    })
    if not image:
        raise HTTPException(status_code=404, detail="이미지를 찾을 수 없습니다.")
    return Response(content=image["content"], media_type=image["content_type"], headers={
        "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff",
    })


@router.delete("/documents/{document_id}/sheet/cells/{row}/{column}/image")
async def delete_cell_image(
    document_id: str, row: int, column: int, expected_revision: int, tab: str = "main",
    user: UserPublic = Depends(get_current_user),
):
    sheet_id = await _get_tab(document_id, tab, user, require_edit=True)
    sheet = await MongoClientManager.get_db()["drive_sheets"].find_one(
        {"_id": sheet_id, "document_id": document_id}, {"cells": 1},
    )
    cell = (sheet or {}).get("cells", {}).get(f"{row}:{column}", {})
    image_id = cell.get("image")
    if not image_id:
        raise HTTPException(status_code=404, detail="셀에 이미지가 없습니다.")
    field = f"cells.{row}:{column}"
    result = await MongoClientManager.get_db()["drive_sheets"].update_one(
        {"_id": sheet_id, "document_id": document_id, f"{field}.revision": expected_revision, f"{field}.image": image_id},
        {"$set": {field: {
            "value": "", "revision": expected_revision + 1,
            "edited_by": str(user.id), "edited_at": datetime.now(timezone.utc).isoformat(),
        }}, "$inc": {"version": 1}},
    )
    if not result.modified_count:
        raise HTTPException(status_code=409, detail="다른 사용자가 셀을 수정했습니다. 새로고침 후 다시 시도해 주세요.")
    await MongoClientManager.get_db()["drive_sheet_images"].delete_one({"_id": image_id, "document_id": document_id})
    await _record_sheet_history(document_id, user, "시트 이미지 삭제", {"sheet": tab, "cell": f"{row}:{column}"})
    return {"revision": expected_revision + 1}


@router.post("/documents/{document_id}/sheet/{dimension}")
async def extend_sheet(
    document_id: str, dimension: str, payload: SheetResize, tab: str = "main",
    user: UserPublic = Depends(get_current_user),
):
    sheet_id = await _get_tab(document_id, tab, user, require_edit=True)
    if dimension not in {"rows", "columns"}:
        raise HTTPException(status_code=400, detail="잘못된 시트 크기입니다.")
    collection = MongoClientManager.get_db()["drive_sheets"]
    if tab == "main":
        await collection.update_one({"_id": sheet_id}, {"$setOnInsert": _base_sheet(document_id)}, upsert=True)
    doc = await collection.find_one({"_id": sheet_id, "document_id": document_id}, {dimension: 1, "version": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="시트를 찾을 수 없습니다.")
    if doc[dimension] >= (200 if dimension == "rows" else 26):
        raise HTTPException(status_code=400, detail="시트의 최대 크기입니다.")
    result = await collection.update_one(
        {"_id": sheet_id, "document_id": document_id, "version": payload.expected_version},
        {"$inc": {dimension: 1, "version": 1}},
    )
    if not result.modified_count:
        raise HTTPException(status_code=409, detail="시트가 변경되었습니다. 새로고침한 뒤 다시 시도해 주세요.")
    await _record_sheet_history(document_id, user, "시트 크기 변경", {"dimension": dimension})
    return await get_sheet(document_id, tab, user)
