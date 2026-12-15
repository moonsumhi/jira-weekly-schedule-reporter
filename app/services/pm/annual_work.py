"""연간 기준정보는 원본 ID만 참조한다. 회차일이 속한 연도의 규칙 연결을 상속한다."""
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal

from bson import ObjectId
from fastapi import HTTPException
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError

from app.db.mongo import MongoClientManager as DB
from app.models.pm.issue import canonical_issue_status
from app.models.pm.recurring_issue import RecurrenceRule
from app.services.pm.issue_service import assignee_display_name
from app.services.pm.permission import require_pm_member
from app.services.pm.recurring_issue_service import preview_year
from app.utils.mongo import oid
from app.utils.time import kst_calendar_date

LinkKind = Literal["issues", "templates"]


def collection():
    return DB.get_db()[DB.PM_ANNUAL_WORK]


def planned_months(work: dict) -> list[int]:
    """기존 단일 계획 월은 데이터를 일괄 변경하지 않고 읽을 때 변환한다."""
    if work.get("planned_months") is not None:
        return work["planned_months"]
    return [work["planned_month"]] if work.get("planned_month") else []


def require_pm(user):
    if not user.is_admin and "pm" not in user.permissions:
        raise HTTPException(403, "스케줄 관리 권한이 필요합니다.")
    return user


def can_edit(work, user):
    return user.is_admin or oid(user.id) in (work["created_by"], work["owner_id"])


async def editable(work_id, user):
    require_pm(user)
    work = await collection().find_one({"_id": oid(work_id)})
    if not work:
        raise HTTPException(404, "연간 업무가 없습니다.")
    if not can_edit(work, user):
        raise HTTPException(403, "등록자, 관리 담당자 또는 관리자만 변경할 수 있습니다.")
    return work


async def attach(work, kind: LinkKind, item_id, project_id):
    if not work["active"]:
        raise HTTPException(409, "미사용 업무입니다. 사용으로 변경한 뒤 연결하세요.")
    try:
        result = await collection().update_one(
            {"_id": work["_id"], "active": True, "year": work["year"], f"{kind}.id": {"$ne": item_id}},
            {"$push": {kind: {"id": item_id, "project_id": project_id}}},
        )
    except DuplicateKeyError:
        raise HTTPException(409, "다른 연간 업무에 이미 연결되어 있습니다.")
    if not result.matched_count:
        raise HTTPException(409, "이미 연결되었거나 업무가 변경되었습니다. 새로고침해 주세요.")


async def detach(work, kind: LinkKind, item_id):
    await collection().update_one({"_id": work["_id"]}, {"$pull": {kind: {"id": item_id}}})


@asynccontextmanager
async def new_link(work_id, user, kind: LinkKind, project_id):
    """기존 등록 API에서만 호출. 새 ID를 미리 연결하고 원본 저장 실패 시 해제한다."""
    if work_id is None:
        yield {}
        return
    work = await editable(work_id, user)
    item_id = ObjectId()
    await attach(work, kind, item_id, oid(project_id))
    try:
        yield {"_id": item_id}
    except Exception:
        await detach(work, kind, item_id)
        raise


async def link_template(work_id, item_id, user):
    work = await editable(work_id, user)
    target = oid(item_id)
    item = await DB.get_recurring_issue_templates_collection().find_one({"_id": target}, {"project_id": 1})
    if not item:
        raise HTTPException(404, "연결할 반복 규칙이 없습니다.")
    await require_pm_member(user, str(item["project_id"]))
    await attach(work, "templates", target, item["project_id"])


async def unlink(work_id, kind: LinkKind, item_id, user):
    work = await editable(work_id, user)
    target = oid(item_id)
    link = next((link for link in work.get(kind, []) if link["id"] == target), None)
    if not link:
        raise HTTPException(404, "연결을 찾을 수 없습니다.")
    await require_pm_member(user, str(link["project_id"]))
    await detach(work, kind, target)


async def copy_previous_year(year: int, user=None):
    """자동 이월은 활성 반복업무만, 사용자의 전년도 복사는 일반 기준정보도 포함한다."""
    automatic = user is None
    query = {"year": year - 1}
    if automatic:
        query.update({"active": True, "templates.0": {"$exists": True}, "carried_to": {"$ne": year}})
    source = await collection().find(query).to_list(None)
    ids = [link["id"] for work in source if work["active"] for link in work.get("templates", [])]
    available = set()
    if ids:
        templates = await DB.get_recurring_issue_templates_collection().find(
            {"_id": {"$in": ids}, "active": {"$ne": False}}, {"project_id": 1}
        ).to_list(None)
        project_filter = {"_id": {"$in": list({t["project_id"] for t in templates})},
                          "deleted_at": None, "is_deleted": {"$ne": True}}
        projects = await DB.get_pm_projects_collection().distinct("_id", project_filter)
        available = {(t["_id"], t["project_id"]) for t in templates if t["project_id"] in projects}
    allowed = await project_keys(user) if not automatic and available else {}
    occupied = set(await collection().distinct("templates.id", {"year": year})) if available else set()
    copied = 0
    for work in source:
        active_links = [link for link in work.get("templates", [])
                        if work["active"] and (link["id"], link["project_id"]) in available]
        links = [link for link in active_links if link["id"] not in occupied]
        if not links and (automatic or active_links):
            continue
        if not automatic and any(link["project_id"] not in allowed for link in links):
            continue
        now = datetime.now(timezone.utc)
        fields = {k: work.get(k) for k in ("name", "category", "description", "owner_id", "active")}
        fields["planned_months"] = planned_months(work)
        # 기존 회차와 완료 내역은 복제하지 않는다. 등록자 권한도 자동 이월에 그대로 유지한다.
        fields.update(year=year, created_at=now, updated_at=now, templates=links,
                      created_by=work["created_by"] if links else oid(user.id))
        try:
            await collection().insert_one(fields)
            copied += 1
        except DuplicateKeyError:
            # 연도·업무명·분류 및 연도·규칙 고유 인덱스가 동시 실행과 중복 연결을 막는다.
            continue
        if links:
            # 새해 업무를 삭제하거나 규칙을 해제한 뒤 다음 자동 실행에서 되살리지 않는다.
            await collection().update_one({"_id": work["_id"], "year": year - 1}, {"$set": {"carried_to": year}})
    return {"copied": copied, "skipped": len(source) - copied}


def _date(value):
    return kst_calendar_date(value).isoformat() if value else None


def _rule_info(link, template, year, today, generated=()):
    base = {"id": str(link["id"]), "name": "삭제된 반복 규칙", "expected": None,
            "all_generated": False,
            "rule": None, "monthly_expected": None, "next_date": None, "active": False, "auto_enabled": False, "missing": []}
    if not template:
        return base
    base.update(name=template["name"], active=template.get("active", True),
                auto_enabled=template.get("auto_enabled", True))
    try:
        rule = RecurrenceRule.model_validate(template["rule"]).model_dump()
        dates = preview_year({**template, "rule": rule}, year)
    except (KeyError, ValidationError, ValueError, TypeError):
        return base
    # 연간 미리보기에는 규칙을 만들기 전의 날짜도 포함된다. 이행 여부는 실제 적용되는 회차일로 확인한다.
    created = _date(template.get("created_at"))
    pending = [d for d in dates if (not created or d >= created) and d not in generated]
    # 과거 규칙의 이력이 없으므로 마지막 변경일 이후의 지난 자동 회차만 확인한다.
    since = _date(template.get("updated_at") or template.get("created_at"))
    if since and base["active"] and base["auto_enabled"]:
        base["missing"] = [d for d in pending if since < d < today]
    months = Counter(int(d[5:7]) for d in dates)
    return {**base, "rule": rule, "expected": len(dates), "all_generated": not pending,
            "monthly_expected": [months[m] for m in range(1, 13)],
            "next_date": next((d for d in pending if d >= today), None)}


def _visible(work, allowed):
    return all(link["project_id"] in allowed for kind in ("issues", "templates") for link in work.get(kind, []))


def _issue_info(issue, people, projects):
    return {
        "id": str(issue["_id"]), "project_id": str(issue["project_id"]),
        "key": f'{projects[issue["project_id"]]}-{issue["number"]}', "title": issue["title"],
        "status": canonical_issue_status(issue["status"]),
        "assignee": assignee_display_name(issue, people.get(issue.get("assignee_id"))),
        "start": _date(issue.get("start_date")), "due": _date(issue.get("due_date")),
        "occurrence_date": issue.get("occurrence_date"),
        "template_id": str(issue["recurring_template_id"]) if issue.get("recurring_template_id") else None,
    }


async def project_keys(user):
    query = {"deleted_at": None, "is_deleted": {"$ne": True}}
    if not user.is_admin:
        ids = await DB.get_pm_project_members_collection().distinct("project_id", {"user_id": oid(user.id)})
        query["_id"] = {"$in": ids}
    docs = await DB.get_pm_projects_collection().find(query, {"key": 1}).to_list(None)
    return {p["_id"]: p["key"] for p in docs}


async def overview(year, user):
    """한 번에 원본을 읽어 연간 업무별로 묶는다. 상태·담당자·기한은 캐시하지 않는다."""
    works = await collection().find({"year": year}).sort([("category", 1), ("name", 1)]).to_list(None)
    if not works:
        return []
    projects = await project_keys(user)

    def links(kind):
        return {link["id"]: work["_id"] for work in works for link in work.get(kind, [])
                if link["project_id"] in projects}

    direct, recurring = links("issues"), links("templates")
    rules = await DB.get_recurring_issue_templates_collection().find(
        {"_id": {"$in": list(recurring)}, "project_id": {"$in": list(projects)}},
        {"name": 1, "rule": 1, "active": 1, "auto_enabled": 1, "created_at": 1, "updated_at": 1},
    ).to_list(None)
    templates = {t["_id"]: t for t in rules}
    issues = await DB.get_pm_issues_collection().find({
        "project_id": {"$in": list(projects)},
        "$or": [
            {"_id": {"$in": list(direct)}},
            {"recurring_template_id": {"$in": list(recurring)},
             "occurrence_date": {"$gte": f"{year}-01-01", "$lt": f"{year + 1}-01-01"}},
        ],
    }, {k: 1 for k in ("project_id", "number", "title", "assignee_id", "assignee_name_snapshot",
                       "start_date", "due_date", "status", "recurring_template_id", "occurrence_date")}).to_list(None)
    user_ids = {w["owner_id"] for w in works} | {i["assignee_id"] for i in issues if i.get("assignee_id")}
    users = await DB.get_users_collection().find({"_id": {"$in": list(user_ids)}},
                                                  {"full_name": 1, "email": 1}).to_list(None)
    people = {u["_id"]: u for u in users}
    grouped = defaultdict(list)
    generated = defaultdict(set)
    for issue in issues:
        if issue.get("recurring_template_id"):
            generated[issue["recurring_template_id"]].add(issue["occurrence_date"])
        wid = direct.get(issue["_id"]) or recurring[issue["recurring_template_id"]]
        grouped[wid].append(_issue_info(issue, people, projects))

    result = []
    today = _date(datetime.now(timezone.utc))
    for work in works:
        owner = people.get(work["owner_id"], {})
        months = planned_months(work)
        result.append({
            "id": str(work["_id"]), "year": year, "name": work["name"], "category": work["category"],
            "description": work["description"], "owner_id": str(work["owner_id"]),
            "owner": owner.get("full_name") or owner.get("email") or "삭제된 회원",
            "active": work["active"], "manual_target": work.get("manual_target"),
            "planned_months": months, "planned_month": months[0] if months else None,
            "editable": can_edit(work, user), "restricted": not _visible(work, projects),
            "templates": [_rule_info(link, templates.get(link["id"]), year, today, generated[link["id"]])
                          for link in work.get("templates", []) if link["project_id"] in projects],
            "issues": sorted(grouped[work["_id"]], key=lambda i: i["due"] or "9999"),
        })
    return result


async def annotate_calendar(docs, user):
    """기존 달력에서 조회한 이슈에 접근 가능한 연결만 추가한다."""
    if not docs or (not user.is_admin and "pm" not in user.permissions):
        return
    projects = await project_keys(user)
    items = [d for d in docs if d.get("project_id") in projects and (d.get("due_date") or d.get("start_date"))]
    if not items:
        return
    direct = {d["_id"]: d for d in items}
    recurring = defaultdict(list)
    for issue in items:
        if issue.get("recurring_template_id") and issue.get("occurrence_date"):
            recurring[(issue["recurring_template_id"], issue["occurrence_date"][:4])].append(issue)
    works = await collection().find({"$or": [
        {"issues.id": {"$in": list(direct)}},
        {"templates.id": {"$in": list({key[0] for key in recurring})}},
    ]}, {"year": 1, "name": 1, "issues": 1, "templates": 1}).to_list(None)
    for work in works:
        linked = [direct[i["id"]] for i in work.get("issues", []) if i["id"] in direct]
        for link in work.get("templates", []):
            linked.extend(recurring.get((link["id"], str(work["year"])), []))
        for issue in linked:
            issue["annual_work_id"] = str(work["_id"])
            issue["annual_work_name"] = f'{work["year"]} · {work["name"]}'
