from __future__ import annotations

from datetime import timedelta
from typing import Literal

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.db.mongo import MongoClientManager
from app.models.pm.issue import IssuePriority
from app.models.user import UserPublic
from app.services.pm.annual_work import annotate_calendar
from app.routers.auth import get_current_user
from app.services.pm.issue_service import attach_linked_sr_info, enrich_issue
from app.utils.time import KST, TimeUtil

router = APIRouter()


async def _dashboard_issue_docs(issues_col, query):
    """Select the earliest deadlines before the 50-row cap, with undated work last."""
    return await issues_col.aggregate([
        {"$match": query},
        {"$set": {"_undated": {"$eq": [{"$ifNull": ["$due_date", None]}, None]}}},
        {"$sort": {"_undated": 1, "due_date": 1, "updated_at": -1, "_id": 1}},
        {"$limit": 50},
        {"$unset": "_undated"},
    ]).to_list(None)


@router.get("/my-issues")
async def get_my_open_issues(current_user: UserPublic = Depends(get_current_user), include_annual: bool = False):
    """홈의 내 일감: 오래된 지연 건도 빠지지 않도록 담당 미완료 이슈 전체를 반환."""
    issues_col = MongoClientManager.get_pm_issues_collection()
    docs = await issues_col.find({
        "assignee_id": ObjectId(current_user.id),
        "type": {"$ne": "EPIC"},
        "status": {"$nin": ["DONE", "IMPLEMENTED"]},
    }).sort("updated_at", -1).to_list(None)
    await attach_linked_sr_info(docs)
    if include_annual:
        await annotate_calendar(docs, current_user)
    return [await enrich_issue(doc) for doc in docs]


@router.get("")
async def get_dashboard(
    current_user: UserPublic = Depends(get_current_user),
    project_id: str | None = None,
    status: Literal["BACKLOG", "TODO", "IN_PROGRESS"] | None = None,
    priority: IssuePriority | None = None,
    due: Literal["overdue", "today", "week", "undated"] | None = None,
):
    """대시보드: 내 이슈 요약 및 프로젝트별 진행 현황."""
    uid = ObjectId(current_user.id)
    issues_col = MongoClientManager.get_pm_issues_collection()
    members_col = MongoClientManager.get_pm_project_members_collection()
    projects_col = MongoClientManager.get_pm_projects_collection()

    filters = {"status": status or {"$nin": ["DONE", "IMPLEMENTED"]}}
    if project_id is not None:
        if not ObjectId.is_valid(project_id):
            raise HTTPException(status_code=422, detail="올바른 프로젝트 ID가 아닙니다.")
        filters["project_id"] = ObjectId(project_id)
    if priority is not None:
        filters["priority"] = priority
    if due is not None:
        today = TimeUtil.now_utc().astimezone(KST).replace(hour=0, minute=0, second=0, microsecond=0)
        if due == "overdue":
            filters["due_date"] = {"$lt": today}
        elif due == "undated":
            filters["due_date"] = None
        else:
            filters["due_date"] = {"$gte": today, "$lt": today + timedelta(days=7 if due == "week" else 1)}

    # 내 프로젝트 목록
    memberships = await members_col.find({"user_id": uid}).to_list(None)
    project_ids = [m["project_id"] for m in memberships]

    # 필터 결과/50건 제한과 무관하게 내 미완료 이슈의 프로젝트를 선택할 수 있다.
    issue_project_ids = await issues_col.distinct("project_id", {
        "$or": [{"assignee_id": uid}, {"reporter_id": uid}],
        "status": {"$nin": ["DONE", "IMPLEMENTED"]},
    })
    filter_projects = await projects_col.find(
        {"_id": {"$in": list(set(project_ids + issue_project_ids))}}, {"name": 1, "key": 1},
    ).sort("key", 1).to_list(None)
    projects_by_id = {p["_id"]: p for p in filter_projects}

    # 내 담당 이슈 (완료 제외)
    my_issues_docs = await _dashboard_issue_docs(issues_col, {
        **filters,
        "assignee_id": uid,
    })
    my_issues = [await enrich_issue(d) for d in my_issues_docs]

    # 내가 만든 이슈 (담당 이슈와 중복 제거, 완료 제외)
    my_issue_ids = {d["id"] for d in my_issues}
    reported_docs = await _dashboard_issue_docs(issues_col, {
        **filters,
        "reporter_id": uid,
    })
    reported_issues = [
        await enrich_issue(d) for d in reported_docs
        if str(d["_id"]) not in my_issue_ids
    ]

    # 프로젝트별 상태 통계
    project_stats = []
    for pid in project_ids:
        project = projects_by_id.get(pid)
        if not project:
            continue
        pipeline = [
            {"$match": {"project_id": pid}},
            {"$group": {"_id": "$status", "count": {"$sum": 1}}},
        ]
        status_counts = await issues_col.aggregate(pipeline).to_list(None)
        counts = {}
        for item in status_counts:
            key = "DONE" if item["_id"] == "IMPLEMENTED" else item["_id"]
            counts[key] = counts.get(key, 0) + item["count"]
        project_stats.append({
            "project_id": str(pid),
            "project_name": project["name"],
            "project_key": project["key"],
            "status_counts": counts,
        })

    # 최근 변경이력 (내 프로젝트 이슈 기준)
    history_col = MongoClientManager.get_pm_issue_history_collection()
    recent_history = await history_col.find({
        "issue_id": {"$in": await issues_col.distinct("_id", {"project_id": {"$in": project_ids}})}
    }).sort("created_at", -1).limit(10).to_list(None)

    return {
        "my_issues": my_issues,
        "reported_issues": reported_issues,
        "project_stats": project_stats,
        "filter_projects": [
            {"id": str(p["_id"]), "name": p["name"], "key": p["key"]} for p in filter_projects
        ],
        "recent_history_count": len(recent_history),
    }
