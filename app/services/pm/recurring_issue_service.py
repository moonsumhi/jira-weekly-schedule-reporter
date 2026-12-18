# app/services/pm/recurring_issue_service.py
"""반복 이슈 템플릿 CRUD + 회차 계산/생성 로직.

- 회차 라벨("8월 2차")은 회차일 순번에서 자동 파생 → 작업 종류와 무관(범용).
- 생성된 이슈는 (recurring_template_id, occurrence_date) 로 중복 방지(idempotent).
- 자동 스케줄러와 즉시 생성 버튼이 같은 생성 로직을 공유한다.
"""
from __future__ import annotations

import calendar
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.db.mongo import MongoClientManager
from app.models.pm.issue import canonical_issue_type
from app.services.pm.issue_service import next_issue_number
from app.utils.time import KST
from app.services.inspection_service import register_recurring


def _col():
    return MongoClientManager.get_recurring_issue_templates_collection()


def _issues_col():
    return MongoClientManager.get_pm_issues_collection()


def to_out(doc: dict) -> dict:
    d = dict(doc)
    if blueprint := d.get("blueprint"):
        d["blueprint"] = {**blueprint, "type": canonical_issue_type(blueprint.get("type", "TASK"))}
    d["id"] = str(d.pop("_id"))
    d["project_id"] = str(d["project_id"]) if isinstance(d.get("project_id"), ObjectId) else d.get("project_id")
    return d


# ── 회차 계산 ────────────────────────────────────────────────────────────────

def _nth_weekday_day(year: int, month: int, weekday: int, week: int) -> Optional[int]:
    """해당 월의 'N째주 X요일' 일(day)을 반환. 없으면 None. (weekday 0=월 … 6=일)"""
    weeks = calendar.monthcalendar(year, month)  # 주 목록, 각 주는 [월..일], 없는 날은 0
    if week == -1:  # 마지막 주
        for w in reversed(weeks):
            if w[weekday] != 0:
                return w[weekday]
        return None
    count = 0
    for w in weeks:
        if w[weekday] != 0:
            count += 1
            if count == week:
                return w[weekday]
    return None  # 예: 그 달에 다섯째 월요일이 없음


def _rule_days(rule: dict, year: int, month: int) -> List[int]:
    """규칙(mode)에 따라 해당 월의 회차일(day) 목록을 정렬해 반환한다."""
    last_day = calendar.monthrange(year, month)[1]
    if rule.get("mode") == "weekday":
        days: set[int] = set()
        for wo in rule.get("weekdays", []):
            d = _nth_weekday_day(year, month, int(wo["weekday"]), int(wo["week"]))
            if d:
                days.add(d)
        return sorted(days)
    # 기본: 특정일 지정
    return sorted({d for d in rule.get("days_of_month", []) if 1 <= d <= last_day})


def compute_occurrences(template: dict, year: int, month: int) -> List[Dict[str, Any]]:
    """해당 연·월의 회차 목록을 계산한다. (생성은 안 함)

    반환 항목: { day, occurrence_date, round_label, title, occurrence_dt(aware UTC) }
    회차 라벨은 날짜순 순번에서 파생하므로 지정 방식(날짜/요일)과 무관하게 동일하다.
    """
    rule = template.get("rule", {})
    if rule.get("freq", "monthly") == "yearly" and rule.get("month") != month:
        return []
    time_str = rule.get("time", "09:00")
    hh, mm = (int(x) for x in time_str.split(":"))
    base_title = template.get("blueprint", {}).get("title", "").strip() or template.get("name", "반복 업무")

    days = _rule_days(rule, year, month)
    out: List[Dict[str, Any]] = []
    for idx, day in enumerate(days):
        round_label = f"{month}월 {idx + 1}차"
        occ_dt_kst = KST.localize(datetime(year, month, day, hh, mm))
        out.append({
            "day": day,
            "occurrence_date": f"{year:04d}-{month:02d}-{day:02d}",
            "round_label": round_label,
            "title": f"{base_title} - {round_label}",
            "occurrence_dt": occ_dt_kst.astimezone(timezone.utc),
        })
    return out


def preview_year(template: dict, year: int) -> list[str]:
    """월 미리보기와 동일한 규칙으로 해당 연도의 회차일만 반환한다."""
    return [occ["occurrence_date"] for month in range(1, 13)
            for occ in compute_occurrences(template, year, month)]


# ── 이슈 생성 ────────────────────────────────────────────────────────────────

async def _existing_issue(template_id: ObjectId, occurrence_date: str) -> Optional[dict]:
    return await _issues_col().find_one({
        "recurring_template_id": template_id,
        "occurrence_date": occurrence_date,
    })


async def _resolve_reporter_id(template: dict) -> Optional[ObjectId]:
    """반복업무 생성자(템플릿 creator)를 회차 이슈의 보고자로 사용한다.

    신규 템플릿은 created_by_id 를 그대로 쓰고, 그 값이 없는 구 템플릿은
    created_by(이메일)로 users 를 조회해 폴백한다.
    """
    rid = template.get("created_by_id")
    if rid:
        return rid if isinstance(rid, ObjectId) else ObjectId(rid)
    email = template.get("created_by")
    if email:
        u = await MongoClientManager.get_users_collection().find_one({"email": email}, {"_id": 1})
        if u:
            return u["_id"]
    return None


async def _create_issue_from_occurrence(
    template: dict, occ: Dict[str, Any],
) -> dict:
    """회차 하나를 실제 이슈로 생성한다. 보고자는 반복업무 생성자."""
    bp = template.get("blueprint", {})
    project_id = template["project_id"]
    pid = project_id if isinstance(project_id, ObjectId) else ObjectId(project_id)
    number = await next_issue_number(pid)
    now = datetime.now(timezone.utc)

    assignee_id = bp.get("assignee_id")
    doc = {
        "project_id": pid,
        "number": number,
        "title": occ["title"],
        "description": bp.get("description"),
        "type": canonical_issue_type(bp.get("type", "TASK")),
        "status": "BACKLOG",
        "priority": bp.get("priority", "MEDIUM"),
        "assignee_id": ObjectId(assignee_id) if assignee_id else None,
        "reporter_id": await _resolve_reporter_id(template),
        "sprint_id": None,
        "epic_id": None,
        "parent_issue_id": None,
        "label_ids": [ObjectId(x) for x in bp.get("label_ids", [])],
        "start_date": occ["occurrence_dt"],
        "due_date": occ["occurrence_dt"],
        "story_points": bp.get("story_points"),
        "effort_md": bp.get("effort_md"),
        "attachments": [],
        "show_on_dashboard": bp.get("show_on_dashboard", False),
        "order": float(number),
        # 반복 메타 (중복 방지 + 시리즈 묶음)
        "recurring_template_id": template["_id"],
        "include_in_inspection": template.get("include_in_inspection", False),
        "occurrence_date": occ["occurrence_date"],
        "round_label": occ["round_label"],
        "created_at": now,
        "updated_at": now,
    }
    res = await _issues_col().insert_one(doc)
    issue = await _issues_col().find_one({"_id": res.inserted_id})
    await register_recurring(issue)
    return issue


async def _generate_once(template: dict, occ: dict) -> tuple[dict, bool]:
    existing = await _existing_issue(template["_id"], occ["occurrence_date"])
    if not existing:
        try:
            return await _create_issue_from_occurrence(template, occ), True
        except DuplicateKeyError:
            existing = await _existing_issue(template["_id"], occ["occurrence_date"])
            if not existing:
                raise
    await register_recurring(existing)
    return existing, False


async def generate_month(
    template: dict, year: int, month: int,
) -> Dict[str, List[dict]]:
    """해당 월의 모든 회차를 생성한다. 이미 있으면 건너뜀. (수동 버튼용)"""
    created: List[dict] = []
    skipped: List[dict] = []
    for occ in compute_occurrences(template, year, month):
        issue, is_new = await _generate_once(template, occ)
        summary = {**_occ_summary(occ), "issue_id": str(issue["_id"])}
        if is_new:
            created.append(summary)
        else:
            skipped.append({**summary, "already_exists": True})
    return {"created": created, "skipped": skipped}


async def generate_due(template: dict, today: datetime) -> List[dict]:
    """오늘 기준 lead 창(회차일-lead_days ~ 회차일)에 든 회차를 생성한다. (스케줄러용)

    한국 날짜 기준 오늘부터 lead_days 뒤까지 검사해 과거를 소급 생성하지 않는다.
    """
    lead = int(template.get("lead_days", 0) or 0)
    today_d = today.astimezone(KST).date() if today.tzinfo else today.date()
    created: List[dict] = []

    # 최대 60일의 사전 생성 기간은 다음다음 달 또는 다음 해까지 걸칠 수 있다.
    end_d = today_d + timedelta(days=lead)
    first_month = today_d.year * 12 + today_d.month - 1
    last_month = end_d.year * 12 + end_d.month - 1
    for month_index in range(first_month, last_month + 1):
        y, m = month_index // 12, month_index % 12 + 1
        for occ in compute_occurrences(template, y, m):
            occ_d = occ["occurrence_dt"].astimezone(KST).date()
            create_from = occ_d - timedelta(days=lead)
            if create_from <= today_d <= occ_d:  # lead 창 안
                issue, is_new = await _generate_once(template, occ)
                if is_new:
                    created.append({**_occ_summary(occ), "issue_id": str(issue["_id"])})
    return created


def _occ_summary(occ: Dict[str, Any]) -> dict:
    return {
        "occurrence_date": occ["occurrence_date"],
        "round_label": occ["round_label"],
        "title": occ["title"],
    }


# ── 템플릿 CRUD ──────────────────────────────────────────────────────────────

async def list_templates(project_id: Optional[str] = None, *, project_ids=None) -> List[dict]:
    q: dict = {}
    if project_id:
        q["project_id"] = ObjectId(project_id)
    elif project_ids is not None:
        q["project_id"] = {"$in": project_ids}
    docs = await _col().find(q).sort("created_at", -1).to_list(None)
    return [to_out(d) for d in docs]


async def get_template(template_id: str) -> Optional[dict]:
    doc = await _col().find_one({"_id": ObjectId(template_id)})
    return doc


async def create_template(data: dict, actor_email: str, actor_id: Optional[str] = None) -> dict:
    now = datetime.now(timezone.utc)
    doc = {
        **data,
        "project_id": ObjectId(data["project_id"]),
        "created_at": now,
        "created_by": actor_email,
        "created_by_id": ObjectId(actor_id) if actor_id else None,
        "updated_at": now,
        "updated_by": actor_email,
    }
    res = await _col().insert_one(doc)
    doc["_id"] = res.inserted_id
    return to_out(doc)


async def patch_template(template_id: str, patch: dict, actor_email: str) -> Optional[dict]:
    clean = {k: v for k, v in patch.items() if v is not None}
    if not clean:
        doc = await _col().find_one({"_id": ObjectId(template_id)})
        return to_out(doc) if doc else None
    clean["updated_at"] = datetime.now(timezone.utc)
    clean["updated_by"] = actor_email
    doc = await _col().find_one_and_update(
        {"_id": ObjectId(template_id)},
        {"$set": clean},
        return_document=True,
    )
    return to_out(doc) if doc else None


async def delete_template(template_id: str) -> bool:
    res = await _col().delete_one({"_id": ObjectId(template_id)})
    return res.deleted_count > 0
