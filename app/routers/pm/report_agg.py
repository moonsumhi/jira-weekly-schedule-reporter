"""PM 보고서 자동 집계 - 이슈 데이터에서 프로젝트별/개인별 현황을 자동 생성."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from bson import ObjectId

from app.db.mongo import MongoClientManager
from app.models.pm.issue import STORED_TASK_TYPES, canonical_issue_status, canonical_issue_type
from app.services.pm.issue_service import assignee_display_name
from app.models.pm.reports import (
    PersonBreakdown, ProjectBreakdown, ReportStats, WorkItem,
)

_STATUS_FROM_HISTORY = {
    "백로그": "BACKLOG", "할 일": "TODO", "진행 중": "IN_PROGRESS",
    "구현완료": "DONE", "IMPLEMENTED": "DONE", "완료": "DONE",
}


def _history_status(value):
    return _STATUS_FROM_HISTORY.get(value, value)


def _calc_stats(completed, in_progress, delayed=None) -> ReportStats:
    # delayed 는 in_progress 의 부분집합이므로 total 에 중복 집계하지 않음
    total = len(completed) + len(in_progress)
    c = len(completed)
    rate = int(c / total * 100) if total > 0 else 0
    return ReportStats(
        total=total, completed=c,
        in_progress=len(in_progress),
        delayed=len(delayed) if delayed else 0,
        completion_rate=rate,
    )


async def aggregate_period(
    start_dt: datetime,
    end_dt: datetime,
    next_start_dt: Optional[datetime] = None,
    next_end_dt: Optional[datetime] = None,
    *, monthly_actuals: bool = False,
) -> tuple[
    list[WorkItem],          # all_items (현재 기간)
    list[WorkItem],          # upcoming_items (차주/차월)
    list[ProjectBreakdown],  # by_project
    list[PersonBreakdown],   # by_person
    ReportStats,             # overall stats
]:
    now = datetime.now(timezone.utc)

    issues_col   = MongoClientManager.get_pm_issues_collection()
    projects_col = MongoClientManager.get_pm_projects_collection()
    orgs_col     = MongoClientManager.get_pm_organizations_collection()
    users_col    = MongoClientManager.get_users_collection()
    sprints_col  = MongoClientManager.get_pm_sprints_collection()

    # ── 캐시 ─────────────────────────────────────────────────────────
    _proj_cache:   dict = {}
    _org_cache:    dict = {}
    _user_cache:   dict = {}
    _sprint_cache: dict = {}
    _epic_cache:   dict = {}
    _parent_cache: dict = {}

    async def get_proj(pid):
        k = str(pid)
        if k not in _proj_cache:
            _proj_cache[k] = await projects_col.find_one({"_id": pid})
        return _proj_cache[k]

    async def get_org(oid):
        k = str(oid)
        if k not in _org_cache:
            _org_cache[k] = await orgs_col.find_one({"_id": oid})
        return _org_cache[k]

    async def get_user(uid):
        if not uid:
            return None
        k = str(uid)
        if k not in _user_cache:
            _user_cache[k] = await users_col.find_one({"_id": uid}, {"full_name": 1, "email": 1})
        return _user_cache[k]

    async def get_sprint(sid):
        if not sid:
            return None
        k = str(sid)
        if k not in _sprint_cache:
            _sprint_cache[k] = await sprints_col.find_one({"_id": sid})
        return _sprint_cache[k]

    async def get_epic(eid):
        if not eid:
            return None
        k = str(eid)
        if k not in _epic_cache:
            _epic_cache[k] = await issues_col.find_one({"_id": eid}, {"title": 1})
        return _epic_cache[k]

    async def get_parent(pid):
        if not pid:
            return None
        k = str(pid)
        if k not in _parent_cache:
            _parent_cache[k] = await issues_col.find_one({"_id": pid}, {"title": 1})
        return _parent_cache[k]

    async def doc_to_item(doc) -> Optional[WorkItem]:
        proj = await get_proj(doc["project_id"])
        if not proj:
            return None
        org = await get_org(proj["org_id"]) if proj.get("org_id") else None
        user = await get_user(doc.get("assignee_id"))
        sprint = await get_sprint(doc.get("sprint_id"))
        epic = await get_epic(doc.get("epic_id"))
        parent = await get_parent(doc.get("parent_issue_id"))

        due_date = doc.get("due_date")
        status = canonical_issue_status(doc.get("status", "BACKLOG"))
        comparison_time = min(now, end_dt) if monthly_actuals else now
        comparable_due = (due_date if monthly_actuals and due_date.tzinfo else due_date.replace(tzinfo=timezone.utc)) if due_date else None
        is_delayed = bool(comparable_due and comparable_due < comparison_time and status != "DONE")

        return WorkItem(
            issue_id=str(doc["_id"]),
            issue_number=doc["number"],
            title=(
                f"{parent['title']} - {doc['title']}"
                if doc.get("type") == "SUB_TASK" and parent and parent.get("title")
                else doc["title"]
            ),
            type=canonical_issue_type(doc["type"]),
            project_id=str(proj["_id"]),
            project_name=proj["name"],
            org_name=org["name"] if org else None,
            assignee_id=str(doc["assignee_id"]) if doc.get("assignee_id") else None,
            assignee_name=assignee_display_name(doc, user),
            status=status,
            priority=doc.get("priority", "MEDIUM"),
            epic_title=epic["title"] if epic else None,
            sprint_name=sprint["name"] if sprint else None,
            start_date=doc.get("start_date"),
            due_date=due_date,
            is_delayed=is_delayed,
            story_points=doc.get("story_points"),
            parent_id=str(doc["parent_issue_id"]) if doc.get("parent_issue_id") else None,
        )

    # end_dt 를 해당일 23:59:59 로 확장 (날짜만 받아온 경우 당일 이슈 누락 방지)
    if end_dt.hour == 0 and end_dt.minute == 0 and end_dt.second == 0:
        end_dt = end_dt.replace(hour=23, minute=59, second=59)
    if next_end_dt and next_end_dt.hour == 0 and next_end_dt.minute == 0 and next_end_dt.second == 0:
        next_end_dt = next_end_dt.replace(hour=23, minute=59, second=59)

    # ── 현재 기간 이슈 쿼리 ──────────────────────────────────────────
    # start_date/due_date 가 기간 내이거나, 진행 중이거나, 기간 내 완료된 것
    # 업무현황과 동일한 기준: TASK/SUB_TASK 타입만 집계
    # 시작일 또는 마감일이 기간 내에 있는 이슈 + 날짜 무관 진행 중 이슈
    _in_range = {"$gte": start_dt, "$lte": end_dt}
    report_types = [*STORED_TASK_TYPES, "SUB_TASK"]
    query = {
        "type": {"$in": report_types},
        "$or": [
            {"start_date": _in_range},
            {"due_date":   _in_range},
            {"status": "IN_PROGRESS"},
        ],
    }
    monthly_candidates = []
    if monthly_actuals:
        cutoff = min(now, end_dt)
        docs = await issues_col.find({
            "type": {"$in": report_types},
            "$or": [{"created_at": {"$lte": cutoff}}, {"created_at": {"$exists": False}}],
        }).sort("number", 1).to_list(None)
        history_col = MongoClientManager.get_pm_issue_history_collection()
        histories = await history_col.find({
            "issue_id": {"$in": [doc["_id"] for doc in docs]}, "field": "status",
        }).sort([("created_at", 1), ("_id", 1)]).to_list(None)
        by_issue = {}
        for entry in histories:
            by_issue.setdefault(entry["issue_id"], []).append(entry)

        def aware(value):
            return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value

        selected = []
        for doc in docs:
            entries = by_issue.get(doc["_id"], [])
            before = [h for h in entries if aware(h["created_at"]) <= cutoff]
            after = [h for h in entries if aware(h["created_at"]) > cutoff]
            status = _history_status(after[0].get("old_value")) if after else (
                _history_status(before[-1].get("new_value")) if before else doc.get("status", "BACKLOG")
            )
            status = _history_status(status or doc.get("status", "BACKLOG"))
            monthly_candidates.append({**doc, "status": status})
            completed_in_month = any(
                start_dt <= aware(h["created_at"]) <= cutoff and _history_status(h.get("new_value")) == "DONE"
                for h in before
            )
            created = aware(doc.get("created_at"))
            initial_status = _history_status(entries[0].get("old_value")) if entries else status
            if initial_status == "DONE" and created and start_dt <= created <= cutoff:
                completed_in_month = True
            start = aware(doc.get("start_date"))
            due = aware(doc.get("due_date"))
            overlaps = bool((start and start_dt <= start <= end_dt) or (due and start_dt <= due <= end_dt) or
                            (start and due and start < start_dt and due > end_dt))
            # Before the month opens, only a matching schedule puts unfinished work in that report.
            # Once it opens, also include ongoing work without dates and that month's completions.
            scheduled = overlaps and status != "DONE"
            ongoing = status == "IN_PROGRESS" and start_dt <= cutoff
            if scheduled or ongoing or (status == "DONE" and completed_in_month):
                selected.append({**doc, "status": status})
        docs = selected
    else:
        docs = await issues_col.find(query).sort("number", 1).to_list(None)

    all_items: list[WorkItem] = []
    for doc in docs:
        item = await doc_to_item(doc)
        if item:
            all_items.append(item)

    # ── 차주/차월 이슈 쿼리 ──────────────────────────────────────────
    upcoming_items: list[WorkItem] = []
    if next_start_dt and next_end_dt:
        existing_ids = {i.issue_id for i in all_items}
        uq = {
            "type": {"$in": STORED_TASK_TYPES},
            "status": {"$in": ["TODO", "BACKLOG"]},
            "$or": [
                {"start_date": {"$gte": next_start_dt, "$lte": next_end_dt}},
                {"due_date":   {"$gte": next_start_dt, "$lte": next_end_dt}},
            ],
        }
        if monthly_actuals:
            udocs = [doc for doc in monthly_candidates if doc.get("type") in STORED_TASK_TYPES
                     and doc.get("status") in {"TODO", "BACKLOG"}
                     and any(next_start_dt <= aware(doc.get(field)) <= next_end_dt
                             for field in ("start_date", "due_date") if doc.get(field))]
        else:
            udocs = await issues_col.find(uq).sort("number", 1).to_list(None)
        for doc in udocs:
            if str(doc["_id"]) in existing_ids:
                continue
            item = await doc_to_item(doc)
            if item:
                upcoming_items.append(item)

    # ── Subtask가 있는 Task 제거 (Gantt/섹션 중복 방지) ─────────────────
    # SUB_TASK의 parent_id 목록을 수집하여 해당 TASK는 표시에서 제외
    subtask_parent_ids = {
        item.parent_id
        for item in all_items + upcoming_items
        if item.type == "SUB_TASK" and item.parent_id
    }
    all_items      = [i for i in all_items      if not (i.type == "TASK" and i.issue_id in subtask_parent_ids)]
    upcoming_items = [i for i in upcoming_items if not (i.type == "TASK" and i.issue_id in subtask_parent_ids)]

    # ── 프로젝트별 / 개인별 분류 ─────────────────────────────────────
    by_project: dict[str, ProjectBreakdown] = {}
    by_person:  dict[str, PersonBreakdown]  = {}

    def classify(item: WorkItem) -> str:
        if item.status == "DONE":
            return "completed"
        return "in_progress"

    def ensure_proj(item: WorkItem):
        pid = item.project_id
        if pid not in by_project:
            by_project[pid] = ProjectBreakdown(
                project_id=pid,
                project_name=item.project_name,
                org_name=item.org_name,
            )
        return by_project[pid]

    def ensure_person(item: WorkItem):
        uid = item.assignee_id or "__unassigned__"
        uname = item.assignee_name or "미지정"
        if uid not in by_person:
            by_person[uid] = PersonBreakdown(user_id=uid, user_name=uname)
        return by_person[uid]

    for item in all_items:
        cat = classify(item)
        getattr(ensure_proj(item), cat).append(item)
        getattr(ensure_person(item), cat).append(item)
        # 진행중이면서 마감일 초과 → delayed 에도 추가 (부분집합, 강조 표시용)
        if cat == "in_progress" and item.is_delayed:
            ensure_proj(item).delayed.append(item)
            ensure_person(item).delayed.append(item)

    for item in upcoming_items:
        ensure_proj(item).upcoming.append(item)
        ensure_person(item).upcoming.append(item)

    # ── 프로젝트 멤버 전체 포함 (이슈 없는 멤버도 표시) ─────────────────
    project_ids = list(by_project.keys())
    if project_ids:
        members_col = MongoClientManager.get_pm_project_members_collection()
        obj_ids = [ObjectId(pid) for pid in project_ids]
        member_docs = await members_col.find(
            {"project_id": {"$in": obj_ids}}
        ).to_list(None)
        for m in member_docs:
            uid = str(m["user_id"])
            if uid not in by_person:
                uname = m.get("user_name") or m.get("user_email") or uid
                by_person[uid] = PersonBreakdown(user_id=uid, user_name=uname)

    # ── 개인별 sub-list 정렬 (시작일 ASC → 마감일 ASC) ──────────────────
    def _item_sort_key(item: WorkItem):
        s = item.start_date.strftime('%Y-%m-%d') if item.start_date else '9999-12-31'
        d = item.due_date.strftime('%Y-%m-%d')   if item.due_date   else '9999-12-31'
        return (s, d)

    for pb in by_person.values():
        pb.completed.sort(key=_item_sort_key)
        pb.in_progress.sort(key=_item_sort_key)
        pb.delayed.sort(key=_item_sort_key)
        pb.upcoming.sort(key=_item_sort_key)

    # ── 통계 계산 ─────────────────────────────────────────────────────
    for pb in by_project.values():
        pb.stats = _calc_stats(pb.completed, pb.in_progress, pb.delayed)

    for pb in by_person.values():
        pb.stats = _calc_stats(pb.completed, pb.in_progress, pb.delayed)

    total = len(all_items)
    c   = sum(1 for i in all_items if i.status == "DONE")
    ip  = total - c
    dl  = sum(1 for i in all_items if i.is_delayed and i.status != "DONE")
    rate = int(c / total * 100) if total > 0 else 0
    stats = ReportStats(
        total=total, completed=c, in_progress=ip,
        delayed=dl, completion_rate=rate,
    )

    return (
        all_items,
        upcoming_items,
        list(by_project.values()),
        list(by_person.values()),
        stats,
    )
