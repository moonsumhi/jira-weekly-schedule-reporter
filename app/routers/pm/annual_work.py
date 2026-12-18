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
Month = Annotated[int, Field(strict=True, ge=1, le=12)]


class WorkInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    year: int = Field(ge=1901, le=9998)
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=80)
    owner_id: str
    description: str = Field(default="", max_length=5000)
    active: bool = Field(default=True, deprecated=True)
    planned_month: int | None = Field(default=None, ge=1, le=12)
    planned_months: list[Month] = Field(default_factory=list, max_length=12)
    manual_target: int | None = Field(default=None, ge=1, le=100000)


async def _fields(body, previous=None):
    data = body.model_dump(exclude={"planned_month"})
    # 구버전 화면에서 미사용 값을 전송해도 모든 연간 업무를 동일하게 처리한다.
    data["active"] = True
    # 구버전에서 등록한 목표는 새 화면에서 기준정보를 수정해도 그대로 둔다.
    if "manual_target" not in body.model_fields_set:
        data.pop("manual_target")
    if "planned_months" in body.model_fields_set:
        data["planned_months"] = sorted(set(body.planned_months))
    else:
        # 구버전 화면에서 첫 달을 그대로 보내거나 생략해도 나머지 선택은 유지한다.
        months = service.planned_months(previous or {})
        if "planned_month" in body.model_fields_set and body.planned_month != (months[0] if months else None):
            months = [body.planned_month] if body.planned_month else []
        data["planned_months"] = months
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
            result = await service.collection().update_one(predicate, {"$set": fields, "$unset": {"planned_month": ""}})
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
