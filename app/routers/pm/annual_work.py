"""연간 업무 기준정보와 원본 연결만 관리한다."""
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import DuplicateKeyError

from app.db.mongo import MongoClientManager as DB
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.services.pm import annual_work as service
from app.utils.mongo import oid

router = APIRouter()


def pm_user(user: UserPublic = Depends(get_current_user)):
    return service.require_pm(user)


User = Annotated[UserPublic, Depends(pm_user)]
Year = Annotated[int, Query(ge=1901, le=9998)]


class WorkInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    year: int = Field(ge=1901, le=9998)
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=80)
    owner_id: str
    description: str = Field(default="", max_length=5000)
    active: bool = True
    planned_month: int | None = Field(default=None, ge=1, le=12)
    manual_target: int | None = Field(default=None, ge=1, le=100000)


async def _fields(body, previous=None):
    data = body.model_dump()
    data["owner_id"] = oid(body.owner_id)
    if not previous or previous["owner_id"] != data["owner_id"]:
        owner = await DB.get_users_collection().find_one(
            {"_id": data["owner_id"], "is_blocked": {"$ne": True}}, {"_id": 1})
        if not owner:
            raise HTTPException(422, "관리 담당자를 다시 선택하세요.")
    data["updated_at"] = datetime.now(timezone.utc)
    return data


async def _save(fields, user, previous=None):
    try:
        if previous:
            predicate = {"_id": previous["_id"]}
            if previous["year"] != fields["year"]:
                predicate.update({"issues.0": {"$exists": False}, "templates.0": {"$exists": False}})
            result = await service.collection().update_one(predicate, {"$set": fields})
            if not result.matched_count:
                raise HTTPException(409, "연결된 항목이 있는 업무는 연도를 변경할 수 없습니다.")
            return {"id": str(previous["_id"])}
        result = await service.collection().insert_one({
            **fields, "created_by": oid(user.id), "created_at": fields["updated_at"],
        })
        return {"id": str(result.inserted_id)}
    except DuplicateKeyError:
        raise HTTPException(409, "같은 연도와 분류에 동일한 업무명이 있습니다.")


@router.get("")
async def list_work(year: Year, user: User):
    return await service.overview(year, user)


@router.post("", status_code=201)
async def create_work(body: WorkInput, user: User):
    return await _save(await _fields(body), user)


@router.post("/copy")
async def copy_previous(year: Year, user: User):
    return await service.copy_previous_year(year, user)


@router.put("/{work_id}")
async def update_work(work_id: str, body: WorkInput, user: User):
    previous = await service.editable(work_id, user)
    return await _save(await _fields(body, previous), user, previous)


@router.delete("/{work_id}", status_code=204)
async def delete_work(work_id: str, user: User):
    work = await service.editable(work_id, user)
    await service.collection().delete_one({"_id": work["_id"]})


@router.put("/{work_id}/templates/{item_id}", status_code=204)
async def link_template(work_id: str, item_id: str, user: User):
    await service.link_template(work_id, item_id, user)


@router.delete("/{work_id}/{kind}/{item_id}", status_code=204)
async def unlink(work_id: str, kind: service.LinkKind, item_id: str, user: User):
    await service.unlink(work_id, kind, item_id, user)
