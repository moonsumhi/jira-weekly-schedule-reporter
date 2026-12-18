from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import List

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.db.mongo import MongoClientManager
from app.models.user import UserPublic
from app.models.pm.project import (
    ProjectCreate, ProjectPatch, ProjectOut,
    ProjectMemberAdd, ProjectMemberOut, ProjectMemberRolePatch,
    FavoriteOrderPatch,
    ProjectIssueSearchItem, ProjectIssueSearchOut, ProjectAccessRequestCreate, ProjectAccessRequestOut,
)
from app.models.pm.issue import canonical_issue_status, canonical_issue_type
from app.routers.auth import get_current_user
from app.services.pm.permission import require_pm_admin, require_pm_member

router = APIRouter()


def _proj_to_out(doc: dict, favorite_orders: dict[str, float] | None = None) -> ProjectOut:
    order = (favorite_orders or {}).get(str(doc["_id"]))
    return ProjectOut(
        id=str(doc["_id"]),
        org_id=str(doc["org_id"]),
        name=doc["name"],
        key=doc["key"],
        description=doc.get("description"),
        is_sr_default=bool(doc.get("is_sr_default", False)),
        is_favorite=order is not None,
        favorite_order=order,
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


async def _favorite_orders(user_id: str) -> dict[str, float]:
    """사용자가 즐겨찾기한 프로젝트 id → 정렬 순서(order) 매핑."""
    col = MongoClientManager.get_pm_project_favorites_collection()
    docs = await col.find({"user_id": ObjectId(user_id)}).to_list(None)
    return {str(d["project_id"]): d.get("order", 0.0) for d in docs}


# ── 프로젝트 CRUD ──────────────────────────────────────────────────

@router.get("", response_model=List[ProjectOut])
async def list_projects(current_user: UserPublic = Depends(get_current_user)):
    """프로젝트 이름은 모두 공개하되 미가입 프로젝트의 상세 정보는 제한한다."""
    projects_col = MongoClientManager.get_pm_projects_collection()
    docs = await projects_col.find({}).sort("created_at", -1).to_list(None)
    uid = ObjectId(current_user.id)
    member_docs = await MongoClientManager.get_pm_project_members_collection().find(
        {"user_id": uid}, {"project_id": 1, "role": 1}
    ).to_list(None)
    member_ids = {m["project_id"] for m in member_docs}
    managed_ids = {m["project_id"] for m in member_docs if m.get("role") in ("ADMIN", "PROJECT_MANAGER")}
    if current_user.is_admin:
        managed_ids = {doc["_id"] for doc in docs}
    pending_counts: dict[ObjectId, int] = {}
    if managed_ids:
        pending = await MongoClientManager.get_pm_project_access_requests_collection().aggregate([
            {"$match": {"project_id": {"$in": list(managed_ids)}, "status": "PENDING"}},
            {"$group": {"_id": "$project_id", "count": {"$sum": 1}}},
        ]).to_list(None)
        pending_counts = {item["_id"]: item["count"] for item in pending}
    request_docs = await MongoClientManager.get_pm_project_access_requests_collection().find(
        {"user_id": uid}, {"project_id": 1, "status": 1}
    ).to_list(None)
    request_status = {r["project_id"]: r["status"] for r in request_docs}
    favorite_orders = await _favorite_orders(current_user.id)
    result = []
    for doc in docs:
        has_access = current_user.is_admin or doc["_id"] in member_ids
        project = _proj_to_out(doc, favorite_orders if has_access else None)
        project.has_access = has_access
        project.pending_access_request_count = pending_counts.get(doc["_id"], 0)
        if not has_access:
            project.description = None
            project.is_sr_default = False
            status_value = request_status.get(doc["_id"])
            project.access_request_status = status_value if status_value in ("PENDING", "REJECTED") else None
        result.append(project)
    return result


@router.get("/search/issues", response_model=ProjectIssueSearchOut)
async def search_project_issues(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1_000_000),
    current_user: UserPublic = Depends(get_current_user),
):
    """접근 가능한 프로젝트의 일감 제목을 검색하고 소속 프로젝트를 함께 반환한다."""
    term = q.strip()
    if not term:
        return ProjectIssueSearchOut(items=[], has_more=False)

    project_query: dict = {"deleted_at": None, "is_deleted": {"$ne": True}}
    if not current_user.is_admin:
        memberships = await MongoClientManager.get_pm_project_members_collection().find(
            {"user_id": ObjectId(current_user.id)}, {"project_id": 1}
        ).to_list(None)
        project_query["_id"] = {"$in": [m["project_id"] for m in memberships]}

    projects = await MongoClientManager.get_pm_projects_collection().find(
        project_query, {"name": 1, "key": 1}
    ).to_list(None)
    if not projects:
        return ProjectIssueSearchOut(items=[], has_more=False)

    projects_by_id = {p["_id"]: p for p in projects}
    query = {
        "project_id": {"$in": list(projects_by_id)},
        "title": {"$regex": re.escape(term), "$options": "i"},
        "deleted_at": None,
        "is_deleted": {"$ne": True},
    }
    # Fetch just one extra row to keep pagination bounded without counting all hits.
    docs = await MongoClientManager.get_pm_issues_collection().find(
        query, {"project_id": 1, "number": 1, "title": 1, "type": 1, "status": 1}
    ).sort([("updated_at", -1), ("_id", -1)]).skip(offset).limit(limit + 1).max_time_ms(5000).to_list(limit + 1)
    items = []
    for doc in docs[:limit]:
        project = projects_by_id[doc["project_id"]]
        items.append(ProjectIssueSearchItem(
            id=str(doc["_id"]),
            key=f"{project['key']}-{doc['number']}",
            number=doc["number"],
            title=doc["title"],
            type=canonical_issue_type(doc.get("type", "TASK")),
            status=canonical_issue_status(doc.get("status", "BACKLOG")),
            project_id=str(project["_id"]),
            project_key=project["key"],
            project_name=project["name"],
        ))
    return ProjectIssueSearchOut(items=items, has_more=len(docs) > limit)


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    body: ProjectCreate,
    current_user: UserPublic = Depends(get_current_user),
):
    projects_col = MongoClientManager.get_pm_projects_collection()
    members_col = MongoClientManager.get_pm_project_members_collection()

    # 조직 내 key 중복 체크
    if await projects_col.find_one({"org_id": ObjectId(body.org_id), "key": body.key}):
        raise HTTPException(status_code=409, detail="이미 사용 중인 프로젝트 키입니다.")

    now = datetime.now(timezone.utc)
    result = await projects_col.insert_one({
        "org_id": ObjectId(body.org_id),
        "name": body.name,
        "key": body.key,
        "description": body.description,
        "created_at": now,
        "updated_at": now,
    })
    project_id = result.inserted_id

    users_col = MongoClientManager.get_users_collection()
    creator = await users_col.find_one({"_id": ObjectId(current_user.id)}, {"email": 1, "full_name": 1})

    # 생성자를 ADMIN으로 자동 추가
    await members_col.insert_one({
        "project_id": project_id,
        "user_id": ObjectId(current_user.id),
        "user_email": creator["email"] if creator else current_user.email,
        "user_name": creator.get("full_name") or "" if creator else "",
        "role": "ADMIN",
        "joined_at": now,
    })

    # 조직 멤버를 프로젝트에 자동 추가 (생성자 제외, 이미 추가된 경우 스킵)
    org_members_col = MongoClientManager.get_pm_org_members_collection()
    org_members = await org_members_col.find({"org_id": ObjectId(body.org_id)}).to_list(None)
    creator_id = ObjectId(current_user.id)
    for om in org_members:
        if om["user_id"] == creator_id:
            continue
        project_role = "ADMIN" if om["role"] == "ADMIN" else "DEVELOPER"
        already = await members_col.find_one({"project_id": project_id, "user_id": om["user_id"]})
        if not already:
            await members_col.insert_one({
                "project_id": project_id,
                "user_id": om["user_id"],
                "user_email": om["user_email"],
                "user_name": om.get("user_name") or "",
                "role": project_role,
                "joined_at": now,
            })

    doc = await projects_col.find_one({"_id": project_id})
    return _proj_to_out(doc)


def _access_request_to_out(doc: dict) -> ProjectAccessRequestOut:
    return ProjectAccessRequestOut(
        id=str(doc["_id"]),
        project_id=str(doc["project_id"]),
        user_id=str(doc["user_id"]),
        user_name=doc.get("user_name", ""),
        user_email=doc.get("user_email", ""),
        status=doc["status"],
        reason=doc.get("reason"),
        created_at=doc["created_at"],
    )


@router.post("/{project_id}/access-requests", response_model=ProjectAccessRequestOut)
async def request_project_access(
    project_id: str, payload: ProjectAccessRequestCreate,
    current_user: UserPublic = Depends(get_current_user),
):
    if not ObjectId.is_valid(project_id):
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    pid, uid = ObjectId(project_id), ObjectId(current_user.id)
    if not await MongoClientManager.get_pm_projects_collection().find_one({"_id": pid}, {"_id": 1}):
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    members = MongoClientManager.get_pm_project_members_collection()
    if current_user.is_admin or await members.find_one({"project_id": pid, "user_id": uid}):
        raise HTTPException(status_code=409, detail="이미 프로젝트에 접근할 수 있습니다.")
    requests = MongoClientManager.get_pm_project_access_requests_collection()
    existing = await requests.find_one({"project_id": pid, "user_id": uid})
    if existing and existing["status"] == "PENDING":
        return _access_request_to_out(existing)
    user = await MongoClientManager.get_users_collection().find_one(
        {"_id": uid}, {"full_name": 1, "email": 1}
    )
    now = datetime.now(timezone.utc)
    doc = await requests.find_one_and_update(
        {"project_id": pid, "user_id": uid},
        {"$set": {
            "status": "PENDING", "created_at": now,
            "reason": payload.reason,
            "user_name": (user or {}).get("full_name") or "",
            "user_email": (user or {}).get("email") or current_user.email,
        }},
        upsert=True,
        return_document=True,
    )
    return _access_request_to_out(doc)


@router.get("/{project_id}/access-requests", response_model=List[ProjectAccessRequestOut])
async def list_project_access_requests(
    project_id: str, current_user: UserPublic = Depends(get_current_user),
):
    await require_pm_admin(current_user, project_id)
    docs = await MongoClientManager.get_pm_project_access_requests_collection().find(
        {"project_id": ObjectId(project_id), "status": "PENDING"}
    ).sort("created_at", 1).to_list(None)
    return [_access_request_to_out(doc) for doc in docs]


@router.post("/{project_id}/access-requests/{request_id}/approve", response_model=ProjectMemberOut)
async def approve_project_access_request(
    project_id: str, request_id: str, current_user: UserPublic = Depends(get_current_user),
):
    await require_pm_admin(current_user, project_id)
    if not ObjectId.is_valid(request_id):
        raise HTTPException(status_code=404, detail="신청을 찾을 수 없습니다.")
    requests = MongoClientManager.get_pm_project_access_requests_collection()
    doc = await requests.find_one_and_update(
        {"_id": ObjectId(request_id), "project_id": ObjectId(project_id), "status": "PENDING"},
        {"$set": {"status": "APPROVED", "reviewed_at": datetime.now(timezone.utc),
                  "reviewed_by": ObjectId(current_user.id)}},
        return_document=True,
    )
    if not doc:
        raise HTTPException(status_code=409, detail="처리할 대기 신청이 없습니다.")
    members = MongoClientManager.get_pm_project_members_collection()
    now = datetime.now(timezone.utc)
    member = await members.find_one_and_update(
        {"project_id": ObjectId(project_id), "user_id": doc["user_id"]},
        {"$setOnInsert": {
            "user_name": doc["user_name"], "user_email": doc["user_email"],
            "role": "VIEWER", "joined_at": now,
        }},
        upsert=True, return_document=True,
    )
    return ProjectMemberOut(
        id=str(member["_id"]), project_id=project_id, user_id=str(doc["user_id"]),
        user_name=member.get("user_name", ""), user_email=member.get("user_email", ""),
        role=member["role"], joined_at=member["joined_at"],
    )


@router.post("/{project_id}/access-requests/{request_id}/reject", response_model=ProjectAccessRequestOut)
async def reject_project_access_request(
    project_id: str, request_id: str, current_user: UserPublic = Depends(get_current_user),
):
    await require_pm_admin(current_user, project_id)
    if not ObjectId.is_valid(request_id):
        raise HTTPException(status_code=404, detail="신청을 찾을 수 없습니다.")
    doc = await MongoClientManager.get_pm_project_access_requests_collection().find_one_and_update(
        {"_id": ObjectId(request_id), "project_id": ObjectId(project_id), "status": "PENDING"},
        {"$set": {"status": "REJECTED", "reviewed_at": datetime.now(timezone.utc),
                  "reviewed_by": ObjectId(current_user.id)}},
        return_document=True,
    )
    if not doc:
        raise HTTPException(status_code=409, detail="처리할 대기 신청이 없습니다.")
    return _access_request_to_out(doc)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(project_id: str, current_user: UserPublic = Depends(get_current_user)):
    await require_pm_member(current_user, project_id)
    doc = await MongoClientManager.get_pm_projects_collection().find_one({"_id": ObjectId(project_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    favorite_orders = await _favorite_orders(current_user.id)
    return _proj_to_out(doc, favorite_orders)


@router.post("/{project_id}/favorite", response_model=ProjectOut)
async def toggle_project_favorite(project_id: str, current_user: UserPublic = Depends(get_current_user)):
    """즐겨찾기는 사용자별 개인 설정 — 로그인한 사용자 자신에게만 적용된다."""
    await require_pm_member(current_user, project_id)
    doc = await MongoClientManager.get_pm_projects_collection().find_one({"_id": ObjectId(project_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")

    col = MongoClientManager.get_pm_project_favorites_collection()
    uid = ObjectId(current_user.id)
    pid = ObjectId(project_id)
    existing = await col.find_one({"user_id": uid, "project_id": pid})
    if existing:
        await col.delete_one({"_id": existing["_id"]})
        return _proj_to_out(doc)

    # 새로 즐겨찾기하면 기존 즐겨찾기들 맨 뒤(가장 나중 순서)에 추가된다.
    last = await col.find_one({"user_id": uid}, sort=[("order", -1)])
    next_order = (last["order"] + 1) if last else 0.0
    await col.insert_one({
        "user_id": uid, "project_id": pid, "order": next_order,
        "created_at": datetime.now(timezone.utc),
    })
    return _proj_to_out(doc, {project_id: next_order})


@router.put("/favorites/order", status_code=status.HTTP_204_NO_CONTENT)
async def reorder_favorite_projects(
    body: FavoriteOrderPatch,
    current_user: UserPublic = Depends(get_current_user),
):
    """즐겨찾기 프로젝트를 드래그로 재정렬한 순서를 저장한다 (사용자별)."""
    col = MongoClientManager.get_pm_project_favorites_collection()
    uid = ObjectId(current_user.id)
    for idx, pid in enumerate(body.project_ids):
        await col.update_one(
            {"user_id": uid, "project_id": ObjectId(pid)},
            {"$set": {"order": float(idx)}},
        )


@router.delete("/favorites", status_code=status.HTTP_204_NO_CONTENT)
async def clear_favorite_projects(current_user: UserPublic = Depends(get_current_user)):
    """내 즐겨찾기를 전부 해제한다."""
    col = MongoClientManager.get_pm_project_favorites_collection()
    await col.delete_many({"user_id": ObjectId(current_user.id)})


@router.patch("/{project_id}", response_model=ProjectOut)
async def patch_project(
    project_id: str,
    body: ProjectPatch,
    current_user: UserPublic = Depends(get_current_user),
):
    await require_pm_admin(current_user, project_id)
    col = MongoClientManager.get_pm_projects_collection()

    # exclude_unset=True: 요청에서 명시적으로 보낸 필드만 업데이트 (None 포함)
    update = {k: v for k, v in body.model_dump(exclude_unset=True).items()}
    update["updated_at"] = datetime.now(timezone.utc)

    doc = await col.find_one_and_update(
        {"_id": ObjectId(project_id)},
        {"$set": update},
        return_document=True,
    )
    if not doc:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    favorite_orders = await _favorite_orders(current_user.id)
    return _proj_to_out(doc, favorite_orders)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: str, current_user: UserPublic = Depends(get_current_user)):
    await require_pm_admin(current_user, project_id, roles=["ADMIN"])
    pid = ObjectId(project_id)

    # 이슈 ID 수집 (comment/history 삭제에 사용)
    issues_col = MongoClientManager.get_pm_issues_collection()
    issue_ids = [d["_id"] async for d in issues_col.find({"project_id": pid}, {"_id": 1})]

    # 연관 데이터 일괄 삭제
    await MongoClientManager.get_pm_issue_comments_collection().delete_many({"issue_id": {"$in": issue_ids}})
    await MongoClientManager.get_pm_issue_history_collection().delete_many({"issue_id": {"$in": issue_ids}})
    await issues_col.delete_many({"project_id": pid})
    await MongoClientManager.get_pm_project_members_collection().delete_many({"project_id": pid})
    await MongoClientManager.get_pm_project_favorites_collection().delete_many({"project_id": pid})
    await MongoClientManager.get_pm_project_access_requests_collection().delete_many({"project_id": pid})
    await MongoClientManager.get_pm_sprints_collection().delete_many({"project_id": pid})
    await MongoClientManager.get_pm_labels_collection().delete_many({"project_id": pid})
    await MongoClientManager.get_pm_projects_collection().delete_one({"_id": pid})

    # 이 프로젝트를 참조하던 SR 연결 정보 초기화
    sr_col = MongoClientManager.get_db()[MongoClientManager.SERVICE_REQUESTS]
    str_pid = str(pid)
    await sr_col.update_many(
        {"$or": [{"related_project_id": pid}, {"converted_project_id": str_pid}]},
        {"$set": {"related_project_id": None, "converted_project_id": None,
                  "related_issue_id": None, "converted_issue_id": None}},
    )


# ── 프로젝트 멤버 ──────────────────────────────────────────────────

@router.get("/{project_id}/members", response_model=List[ProjectMemberOut])
async def list_project_members(project_id: str, current_user: UserPublic = Depends(get_current_user)):
    await require_pm_member(current_user, project_id)
    members_col = MongoClientManager.get_pm_project_members_collection()
    users_col = MongoClientManager.get_users_collection()

    members = await members_col.find({"project_id": ObjectId(project_id)}).to_list(None)
    result = []
    for m in members:
        user = await users_col.find_one({"_id": m["user_id"]}, {"email": 1, "full_name": 1})
        result.append(ProjectMemberOut(
            id=str(m["_id"]),
            project_id=str(m["project_id"]),
            user_id=str(m["user_id"]),
            user_email=user["email"] if user else "",
            user_name=user.get("full_name") or "" if user else "",
            role=m["role"],
            joined_at=m["joined_at"],
        ))
    return result


@router.post("/{project_id}/members", response_model=ProjectMemberOut, status_code=status.HTTP_201_CREATED)
async def add_project_member(
    project_id: str,
    body: ProjectMemberAdd,
    current_user: UserPublic = Depends(get_current_user),
):
    await require_pm_admin(current_user, project_id)
    members_col = MongoClientManager.get_pm_project_members_collection()
    users_col = MongoClientManager.get_users_collection()

    target_user = await users_col.find_one({"_id": ObjectId(body.user_id)})
    if not target_user:
        raise HTTPException(status_code=404, detail="사용자를 찾을 수 없습니다.")

    if await members_col.find_one({"project_id": ObjectId(project_id), "user_id": ObjectId(body.user_id)}):
        raise HTTPException(status_code=409, detail="이미 프로젝트 멤버입니다.")

    now = datetime.now(timezone.utc)
    user_email = target_user["email"]
    user_name = target_user.get("full_name") or ""
    result = await members_col.insert_one({
        "project_id": ObjectId(project_id),
        "user_id": ObjectId(body.user_id),
        "user_email": user_email,
        "user_name": user_name,
        "role": body.role,
        "joined_at": now,
    })
    m = await members_col.find_one({"_id": result.inserted_id})
    return ProjectMemberOut(
        id=str(m["_id"]),
        project_id=str(m["project_id"]),
        user_id=str(m["user_id"]),
        user_email=user_email,
        user_name=user_name,
        role=m["role"],
        joined_at=m["joined_at"],
    )


@router.patch("/{project_id}/members/{user_id}", response_model=ProjectMemberOut)
async def change_project_member_role(
    project_id: str,
    user_id: str,
    body: ProjectMemberRolePatch,
    current_user: UserPublic = Depends(get_current_user),
):
    await require_pm_admin(current_user, project_id, roles=["ADMIN"])
    members_col = MongoClientManager.get_pm_project_members_collection()
    users_col = MongoClientManager.get_users_collection()

    m = await members_col.find_one_and_update(
        {"project_id": ObjectId(project_id), "user_id": ObjectId(user_id)},
        {"$set": {"role": body.role}},
        return_document=True,
    )
    if not m:
        raise HTTPException(status_code=404, detail="멤버를 찾을 수 없습니다.")

    user = await users_col.find_one({"_id": ObjectId(user_id)}, {"email": 1, "full_name": 1})
    return ProjectMemberOut(
        id=str(m["_id"]),
        project_id=str(m["project_id"]),
        user_id=str(m["user_id"]),
        user_email=user["email"] if user else "",
        user_name=user.get("full_name") or "" if user else "",
        role=m["role"],
        joined_at=m["joined_at"],
    )


@router.delete("/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_project_member(
    project_id: str,
    user_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    await require_pm_admin(current_user, project_id, roles=["ADMIN"])
    await MongoClientManager.get_pm_project_members_collection().delete_one(
        {"project_id": ObjectId(project_id), "user_id": ObjectId(user_id)}
    )


# ── SR 기본 프로젝트 설정 ─────────────────────────────────────────────

@router.post("/{project_id}/set-sr-default", response_model=ProjectOut)
async def set_sr_default_project(
    project_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    """이 프로젝트를 SR 기본 프로젝트로 지정 (기존 지정은 자동 해제)."""
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="관리자 권한이 필요합니다.")
    projects_col = MongoClientManager.get_pm_projects_collection()
    now = datetime.now(timezone.utc)
    # 기존 기본 프로젝트 해제
    await projects_col.update_many({"is_sr_default": True}, {"$set": {"is_sr_default": False, "updated_at": now}})
    # 새 기본 프로젝트 지정
    doc = await projects_col.find_one_and_update(
        {"_id": ObjectId(project_id)},
        {"$set": {"is_sr_default": True, "updated_at": now}},
        return_document=True,
    )
    if not doc:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    return _proj_to_out(doc)


@router.delete("/{project_id}/set-sr-default", status_code=status.HTTP_204_NO_CONTENT)
async def clear_sr_default_project(
    project_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    """SR 기본 프로젝트 지정 해제."""
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="관리자 권한이 필요합니다.")
    projects_col = MongoClientManager.get_pm_projects_collection()
    await projects_col.update_one(
        {"_id": ObjectId(project_id)},
        {"$set": {"is_sr_default": False, "updated_at": datetime.now(timezone.utc)}},
    )
