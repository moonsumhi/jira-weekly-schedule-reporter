"""Personal and explicitly shared documents in the shared drive."""

import asyncio
import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from shutil import copyfile
from uuid import uuid4
from typing import Literal

from bson import ObjectId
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
) -> None:
    await _history_collection().insert_one({
        "document_id": document_id,
        "document_title": document_title,
        "action": action,
        "actor_id": actor_id,
        "actor_name": actor_name,
        "owner_id": owner_id,
        "details": details or {},
        "version": version,
        "occurred_at": datetime.now(timezone.utc),
    })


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
        owner_id=owner_id, version=doc["version"],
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
        owner_id=user_id, details={"file_name": file_name, "file_size": size}, version=doc["version"],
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
    entries = await history.find(query).sort("occurred_at", -1).to_list(length=500)
    return [{
        "id": str(entry["_id"]),
        "document_id": entry.get("document_id", document_id),
        "document_title": entry.get("document_title", ""),
        "action": entry.get("action", ""),
        "actor_name": entry.get("actor_name", ""),
        "occurred_at": entry.get("occurred_at"),
        "details": entry.get("details") or {},
        "version": entry.get("version"),
    } for entry in entries]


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
        version=updated.get("version", doc.get("version", 1)),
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
