"""Archive former-user responsibilities and let administrators assign successors."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import re
from uuid import uuid4

from bson import ObjectId
from fastapi import HTTPException

from app.db.mongo import MongoClientManager as DB
from app.utils.mongo import oid

_FINAL_STATUSES = {"DONE", "IMPLEMENTED", "COMPLETED", "CLOSED", "CANCELLED", "REJECTED"}


async def _rows(collection, query, projection=None) -> list[dict]:
    cursor = collection.find(query, projection) if projection is not None else collection.find(query)
    return await cursor.to_list(length=None)


def _text_id(value) -> str:
    return str(value) if value is not None else ""


def _to_object_id(value) -> ObjectId | None:
    if isinstance(value, ObjectId):
        return value
    text = _text_id(value).strip()
    return ObjectId(text) if ObjectId.is_valid(text) else None


def _display_sr_number(sr: dict, project_names: dict[str, str] | None = None) -> str:
    for field in ("sr_no", "number", "key"):
        value = _text_id(sr.get(field)).strip()
        if not value:
            continue
        if re.fullmatch(r"[0-9a-fA-F]{24}", value):
            if project_names and value in project_names:
                return project_names[value]
            continue
        return value
    return "SR 번호 확인 필요"


async def _load_project_names(references) -> dict[str, str]:
    normalized = {_text_id(value).strip() for value in references if value is not None}
    normalized.discard("")
    if not normalized:
        return {}

    object_ids = [ObjectId(value) for value in normalized if ObjectId.is_valid(value)]
    keys = [value for value in normalized if not ObjectId.is_valid(value)]
    clauses = []
    if object_ids:
        clauses.append({"_id": {"$in": object_ids}})
    if keys:
        clauses.append({"key": {"$in": keys}})
    query = clauses[0] if len(clauses) == 1 else {"$or": clauses}
    rows = await _rows(DB.get_pm_projects_collection(), query, {"name": 1, "key": 1})

    names: dict[str, str] = {}
    for row in rows:
        name = row.get("name") or row.get("key") or "이름 없는 프로젝트"
        names[str(row.get("_id"))] = name
        if row.get("key"):
            names[str(row["key"])] = name
    return names


async def _exclude_personal_board_items(items: list[dict]) -> list[dict]:
    """Hide personal boards and their posts, including entries in old archives."""
    post_ids = [
        post_oid for item in items
        if item.get("kind") == "BOARD_POST"
        and (post_oid := _to_object_id(item.get("reference_id")))
    ]
    posts = await _rows(
        DB.get_board_posts_collection(), {"_id": {"$in": post_ids}}, {"_id": 1, "board_id": 1}
    ) if post_ids else []
    post_board_ids = {
        str(post.get("board_id")) for post in posts if post.get("board_id") is not None
    }
    board_oids = [board_oid for value in post_board_ids if (board_oid := _to_object_id(value))]
    boards = await _rows(
        DB.get_boards_collection(), {"_id": {"$in": board_oids}}, {"_id": 1, "is_personal": 1}
    ) if board_oids else []
    boards_by_id = {str(board["_id"]): board for board in boards}
    posts_by_id = {str(post["_id"]): post for post in posts}

    visible = []
    for item in items:
        if item.get("kind") == "PERSONAL_BOARD" or item.get("is_personal_board"):
            continue
        if item.get("kind") == "BOARD_POST":
            post = posts_by_id.get(str(item.get("reference_id")))
            board = boards_by_id.get(str(post.get("board_id"))) if post else None
            if not post or not board or board.get("is_personal"):
                continue
        visible.append(item)
    return visible


async def _refresh_project_labels(items: list[dict]) -> list[dict]:
    """Hydrate old snapshots with current project names and canonical SR labels."""
    sr_items = [item for item in items if item.get("kind") == "SERVICE_REQUEST"]
    issue_items = [item for item in items if item.get("kind") == "PM_ISSUE"]
    sr_ids = [sr_oid for item in sr_items if (sr_oid := _to_object_id(item.get("reference_id")))]
    issue_ids = [issue_oid for item in issue_items if (issue_oid := _to_object_id(item.get("reference_id")))]

    sr_rows = await _rows(
        DB.get_db()[DB.SERVICE_REQUESTS], {"_id": {"$in": sr_ids}},
        {"sr_no": 1, "number": 1, "key": 1, "title": 1, "summary": 1, "status": 1,
         "related_project_id": 1, "converted_project_id": 1, "related_issue_id": 1,
         "converted_issue_id": 1, "converted_task_id": 1},
    ) if sr_ids else []
    sr_by_id = {str(row["_id"]): row for row in sr_rows}
    linked_issue_ids = [
        issue_oid for sr in sr_rows
        for field in ("related_issue_id", "converted_issue_id", "converted_task_id")
        if (issue_oid := _to_object_id(sr.get(field)))
    ]
    all_issue_ids = list({*issue_ids, *linked_issue_ids})
    issue_rows = await _rows(
        DB.get_pm_issues_collection(), {"_id": {"$in": all_issue_ids}},
        {"project_id": 1, "project_key": 1, "number": 1, "title": 1, "status": 1},
    ) if all_issue_ids else []
    issue_by_id = {str(row["_id"]): row for row in issue_rows}

    project_refs = [item.get("reference_id") for item in items if item.get("kind") == "PROJECT_MEMBER"]
    for issue in issue_rows:
        project_refs.extend((issue.get("project_id"), issue.get("project_key")))
    for sr in sr_rows:
        project_refs.extend((sr.get("converted_project_id"), sr.get("related_project_id")))
    project_names = await _load_project_names(project_refs)

    for item in items:
        kind = item.get("kind")
        if kind == "PROJECT_MEMBER":
            project_name = project_names.get(_text_id(item.get("reference_id")))
            if project_name:
                item["title"] = project_name
            elif _to_object_id(item.get("reference_id")):
                item["title"] = "프로젝트 정보 확인 필요"
            continue

        if kind == "PM_ISSUE":
            issue = issue_by_id.get(_text_id(item.get("reference_id")))
            if issue:
                project_ref = issue.get("project_id") or issue.get("project_key")
                project_name = project_names.get(_text_id(project_ref))
                if project_ref:
                    item["project_name"] = project_name or "프로젝트 정보 확인 필요"
                item["status"] = str(issue.get("status") or item.get("status") or "").upper() or None
                title = _text_id(item.get("title"))
                prefix, separator, suffix = title.partition(" · ")
                if separator and re.fullmatch(r"[0-9a-fA-F]{24}", prefix):
                    item["title"] = f"{project_name or '프로젝트'} · {suffix}"
                item["detail"] = f"프로젝트: {project_name}" if project_name else "프로젝트 정보 확인 필요"
            else:
                title = _text_id(item.get("title"))
                prefix, separator, suffix = title.partition(" · ")
                if separator and re.fullmatch(r"[0-9a-fA-F]{24}", prefix):
                    item["title"] = f"프로젝트 정보 확인 필요 · {suffix}"
            continue

        if kind == "SERVICE_REQUEST":
            sr = sr_by_id.get(_text_id(item.get("reference_id")))
            if not sr:
                title = _text_id(item.get("title"))
                prefix, separator, suffix = title.partition(" · ")
                if separator and re.fullmatch(r"[0-9a-fA-F]{24}", prefix):
                    item["title"] = f"SR 번호 확인 필요 · {suffix}"
                item["detail"] = "프로젝트 정보 확인 필요"
                continue

            linked_id = _text_id(sr.get("converted_issue_id") or sr.get("related_issue_id"))
            linked_issue = issue_by_id.get(linked_id, {})
            project_ref = (
                sr.get("converted_project_id") or sr.get("related_project_id")
                or linked_issue.get("project_id") or linked_issue.get("project_key")
            )
            project_name = project_names.get(_text_id(project_ref))
            number = _display_sr_number(sr, project_names)
            title = sr.get("title") or sr.get("summary") or "제목 없음"
            item["title"] = f"{number} · {title}"
            item["status"] = str(sr.get("status") or item.get("status") or "").upper() or None
            item["detail"] = f"프로젝트: {project_name}" if project_name else ""
            if project_ref:
                item["project_name"] = project_name or "프로젝트 정보 확인 필요"

    return items


def _responsibility(kind: str, category: str, title: str, reference_id, **extra) -> dict:
    return {
        "id": uuid4().hex,
        "kind": kind,
        "category": category,
        "title": title or "이름 없는 항목",
        "reference_id": _text_id(reference_id),
        "state": "PENDING",
        "assigned_user_id": None,
        "assigned_user_name": None,
        "transferable": True,
        **extra,
    }


async def capture_departure(user: dict, admin, deleted_at: datetime) -> dict:
    """Create an immutable identity snapshot plus actionable responsibility rows."""
    former_id = user["_id"]
    former_id_text = str(former_id)
    display_name = user.get("full_name") or user.get("email") or "이름 없음"
    items: list[dict] = []

    permissions = list(dict.fromkeys(user.get("permissions") or []))
    if permissions:
        menu_rows = await _rows(
            DB.get_menus_collection(), {"slug": {"$in": permissions}}, {"slug": 1, "title": 1}
        )
        menu_titles = {row.get("slug"): row.get("title") for row in menu_rows}
        for permission in permissions:
            items.append(_responsibility(
                "MENU_PERMISSION", "메뉴 권한", menu_titles.get(permission) or permission,
                permission, detail=f"메뉴 권한: {permission}",
            ))

    org_members = await _rows(DB.get_pm_org_members_collection(), {"user_id": former_id})
    project_members = await _rows(DB.get_pm_project_members_collection(), {"user_id": former_id})
    org_ids = {row.get("org_id") for row in org_members if row.get("org_id")}
    project_ids = {row.get("project_id") for row in project_members if row.get("project_id")}
    orgs = await _rows(DB.get_pm_organizations_collection(), {"_id": {"$in": list(org_ids)}}) if org_ids else []
    projects = await _rows(DB.get_pm_projects_collection(), {"_id": {"$in": list(project_ids)}}) if project_ids else []
    org_names = {row["_id"]: row.get("name") or "이름 없는 조직" for row in orgs}
    project_names = {row["_id"]: row.get("name") or row.get("key") or "이름 없는 프로젝트" for row in projects}

    for member in org_members:
        org_id = member.get("org_id")
        items.append(_responsibility(
            "ORG_MEMBER", "조직 멤버십", org_names.get(org_id, "삭제된 조직"), org_id,
            role=member.get("role", "MEMBER"), detail=f"조직 역할: {member.get('role', 'MEMBER')}",
        ))
    for member in project_members:
        project_id = member.get("project_id")
        items.append(_responsibility(
            "PROJECT_MEMBER", "프로젝트 멤버십", project_names.get(project_id, "삭제된 프로젝트"), project_id,
            role=member.get("role", "DEVELOPER"), detail=f"프로젝트 역할: {member.get('role', 'DEVELOPER')}",
        ))

    issue_rows = await _rows(
        DB.get_pm_issues_collection(), {"assignee_id": former_id},
        {"project_id": 1, "project_key": 1, "number": 1, "title": 1, "status": 1},
    )
    for issue in issue_rows:
        status = str(issue.get("status") or "").upper()
        project_name = project_names.get(issue.get("project_id")) or issue.get("project_key") or "프로젝트"
        key = f"{issue.get('project_key') or project_name}-{issue.get('number')}" if issue.get("number") is not None else project_name
        item = _responsibility(
            "PM_ISSUE", "스케줄 관리 일감", f"{key} · {issue.get('title') or '제목 없음'}", issue["_id"],
            detail=f"{project_name} · 상태: {status or '미정'}", status=status or None,
        )
        if status in _FINAL_STATUSES:
            item.update(state="HISTORY", transferable=False)
        items.append(item)

    sr_collection = DB.get_db()[DB.SERVICE_REQUESTS]
    sr_rows = await _rows(
        sr_collection, {"assignee_id": former_id},
        {"sr_no": 1, "number": 1, "key": 1, "title": 1, "summary": 1, "status": 1},
    )
    for sr in sr_rows:
        status = str(sr.get("status") or "").upper()
        number = sr.get("sr_no") or sr.get("number") or sr.get("key") or "SR 번호 없음"
        item = _responsibility(
            "SERVICE_REQUEST", "SR 담당 업무", f"{number} · {sr.get('title') or sr.get('summary') or '제목 없음'}",
            sr["_id"], detail=f"상태: {status or '미정'}", status=status or None,
        )
        if status in _FINAL_STATUSES:
            item.update(state="HISTORY", transferable=False)
        items.append(item)

    annual_work_rows = await _rows(
        DB.get_pm_annual_work_collection(), {"owner_id": former_id},
        {"year": 1, "name": 1, "category": 1, "active": 1},
    )
    for work in annual_work_rows:
        items.append(_responsibility(
            "ANNUAL_WORK", "연간 업무 관리", work.get("name") or "이름 없는 연간 업무", work["_id"],
            detail=f"{work.get('year', '')}년 · {work.get('category', '')}",
        ))

    # 개인 게시판과 그 게시물은 개인 자료이므로 퇴사자 인계 목록에서 제외한다.
    personal_boards = await _rows(
        DB.get_boards_collection(), {"is_personal": True, "owner_id": former_id_text}, {"_id": 1}
    )
    personal_board_ids = {str(board["_id"]) for board in personal_boards}
    board_posts = await _rows(DB.get_board_posts_collection(), {"owner_id": former_id_text})
    for post in board_posts:
        if str(post.get("board_id")) in personal_board_ids:
            continue
        items.append(_responsibility(
            "BOARD_POST", "게시물 책임", post.get("title") or "제목 없는 게시물", post["_id"],
            detail="작성자와 이력을 유지하고 문서 책임자만 변경합니다.",
            board_id=str(post.get("board_id") or ""), is_personal_board=False,
        ))
    # 협업 관리(공유 드라이브) 문서와 폴더도 소유자가 탈퇴하면 고아 자료가 되므로
    # 기존 자료를 보존한 채 관리 책임을 이관할 수 있게 한다.
    db = DB.get_db()
    drive_documents = await _rows(
        db["drive_documents"], {"owner_id": former_id_text, "is_deleted": {"$ne": True}},
        {"title": 1, "kind": 1, "is_shared": 1},
    )
    for document in drive_documents:
        items.append(_responsibility(
            "DRIVE_DOCUMENT", "협업 관리 문서", document.get("title") or "제목 없는 문서",
            document["_id"], detail=f"문서 유형: {document.get('kind', '문서')} · "
            f"{'공유' if document.get('is_shared') else '개인'}",
        ))
    drive_folders = await _rows(
        db["drive_folders"], {"owner_id": former_id_text, "is_deleted": {"$ne": True}},
        {"title": 1, "is_shared": 1},
    )
    for folder in drive_folders:
        items.append(_responsibility(
            "DRIVE_FOLDER", "협업 관리 폴더", folder.get("title") or "이름 없는 폴더",
            folder["_id"], detail=f"{'공유' if folder.get('is_shared') else '개인'} 폴더",
        ))

    return {
        "former_user_id": former_id_text,
        "former_user_name": display_name,
        "email": user.get("email", ""),
        "team": user.get("team"),
        "employee_number": user.get("employee_number"),
        "position": user.get("position"),
        "permissions": permissions,
        "deleted_at": deleted_at,
        "deleted_by_id": str(admin.id),
        "deleted_by_name": admin.full_name or admin.email,
        "status": "PREPARED",
        "archive_version": 1,
        "items": items,
    }


def _summary(record: dict) -> dict:
    items = record.get("items") or []
    return {
        "id": str(record["_id"]),
        "former_user_id": record.get("former_user_id", ""),
        "former_user_name": record.get("former_user_name", "이름 없음"),
        "email": record.get("email", ""),
        "team": record.get("team"),
        "deleted_at": record.get("deleted_at"),
        "deleted_by_name": record.get("deleted_by_name", ""),
        "item_count": len(items),
        "pending_count": sum(item.get("state") == "PENDING" for item in items),
        "assigned_count": sum(item.get("state") == "ASSIGNED" for item in items),
        "closed_count": sum(item.get("state") == "CLOSED" for item in items),
        "history_count": sum(item.get("state") == "HISTORY" for item in items),
    }


async def list_departures() -> list[dict]:
    records = await DB.get_departed_users_collection().find(
        {"status": "COMPLETE"}
    ).sort("deleted_at", -1).to_list(length=None)
    summaries = []
    for record in records:
        items = await _exclude_personal_board_items(copy.deepcopy(record.get("items") or []))
        summaries.append(_summary({**record, "items": items}))
    return summaries


async def get_departure(departure_id: str) -> dict:
    try:
        record_oid = ObjectId(departure_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="잘못된 퇴사 이력 ID입니다.") from exc
    record = await DB.get_departed_users_collection().find_one({"_id": record_oid})
    if not record:
        raise HTTPException(status_code=404, detail="퇴사 이력을 찾을 수 없습니다.")
    items = await _exclude_personal_board_items(copy.deepcopy(record.get("items") or []))
    items = await _refresh_project_labels(items)
    result = _summary({**record, "items": items})
    result.update({
        "employee_number": record.get("employee_number"),
        "position": record.get("position"),
        "permissions": record.get("permissions", []),
        "deleted_by_id": record.get("deleted_by_id"),
        "items": items,
    })
    for item in result["items"]:
        item["id"] = str(item["id"])
    return result

async def _apply_assignment(record: dict, item: dict, target: dict, admin) -> None:
    target_id = target["_id"]
    former_id = ObjectId(record["former_user_id"])
    target_name = target.get("full_name") or target.get("email") or "이름 없음"
    ref_id = item["reference_id"]
    kind = item["kind"]

    if kind == "MENU_PERMISSION":
        await DB.get_users_collection().update_one(
            {"_id": target_id}, {"$addToSet": {"permissions": ref_id}},
        )
        return

    if kind in {"ORG_MEMBER", "PROJECT_MEMBER"}:
        role = item.get("role") or ("MEMBER" if kind == "ORG_MEMBER" else "DEVELOPER")
        if kind == "ORG_MEMBER":
            org_id = ObjectId(ref_id)
            org = await DB.get_pm_organizations_collection().find_one({"_id": org_id})
            if not org:
                raise HTTPException(status_code=409, detail="대상 조직이 삭제되어 배정할 수 없습니다.")
            members = DB.get_pm_org_members_collection()
            existing_org_membership = await members.find_one({"org_id": org_id, "user_id": target_id})
            if existing_org_membership:
                await members.update_one(
                    {"_id": existing_org_membership["_id"]},
                    {"$set": {"user_email": target["email"], "user_name": target_name, "role": role}},
                )
            else:
                await members.insert_one({
                    "org_id": org_id, "user_id": target_id,
                    "user_email": target["email"], "user_name": target_name,
                    "role": role, "joined_at": datetime.now(timezone.utc),
                })
            # 조직 멤버 추가의 기존 동작과 같이 조직 내 프로젝트 접근도 보장한다.
            projects = await _rows(DB.get_pm_projects_collection(), {"org_id": org_id}, {"_id": 1})
            project_members = DB.get_pm_project_members_collection()
            project_role = "ADMIN" if role == "ADMIN" else "DEVELOPER"
            for project in projects:
                existing_project_membership = await project_members.find_one(
                    {"project_id": project["_id"], "user_id": target_id}
                )
                if existing_project_membership:
                    await project_members.update_one(
                        {"_id": existing_project_membership["_id"]},
                        {"$set": {
                            "user_email": target["email"], "user_name": target_name,
                            "role": project_role,
                        }},
                    )
                else:
                    await project_members.insert_one({
                        "project_id": project["_id"], "user_id": target_id,
                        "user_email": target["email"], "user_name": target_name,
                        "role": project_role, "joined_at": datetime.now(timezone.utc),
                    })
            return

        project_id = ObjectId(ref_id)
        if not await DB.get_pm_projects_collection().find_one({"_id": project_id}):
            raise HTTPException(status_code=409, detail="대상 프로젝트가 삭제되어 배정할 수 없습니다.")
        members = DB.get_pm_project_members_collection()
        existing_membership = await members.find_one({"project_id": project_id, "user_id": target_id})
        if existing_membership:
            await members.update_one(
                {"_id": existing_membership["_id"]},
                {"$set": {"user_email": target["email"], "user_name": target_name, "role": role}},
            )
        else:
            await members.insert_one({
                "project_id": project_id, "user_id": target_id,
                "user_email": target["email"], "user_name": target_name,
                "role": role, "joined_at": datetime.now(timezone.utc),
            })
        return

    if kind == "PM_ISSUE":
        issue_id = ObjectId(ref_id)
        issues = DB.get_pm_issues_collection()
        issue = await issues.find_one({"_id": issue_id})
        if not issue or str(issue.get("assignee_id")) != record["former_user_id"]:
            raise HTTPException(status_code=409, detail="현재 담당자가 바뀌어 재배정할 수 없습니다. 새로고침해 주세요.")
        from app.services.pm.issue_service import record_history

        await issues.update_one(
            {"_id": issue_id, "assignee_id": former_id},
            {"$set": {"assignee_id": target_id}, "$unset": {"assignee_name_snapshot": ""}},
        )
        await record_history(issue_id, oid(admin.id), "assignee_id", record["former_user_name"], target_name)
        return

    if kind == "SERVICE_REQUEST":
        sr_id = ObjectId(ref_id)
        srs = DB.get_db()[DB.SERVICE_REQUESTS]
        sr = await srs.find_one({"_id": sr_id})
        if not sr or str(sr.get("assignee_id")) != record["former_user_id"]:
            raise HTTPException(status_code=409, detail="현재 담당자가 바뀌어 재배정할 수 없습니다. 새로고침해 주세요.")
        from app.services.sr.sr_service import record_sr_history

        old_name = sr.get("assignee_name") or record["former_user_name"]
        await srs.update_one(
            {"_id": sr_id, "assignee_id": former_id},
            {"$set": {"assignee_id": target_id, "assignee_name": target_name}},
        )
        await record_sr_history(str(sr_id), "ASSIGNEE_CHANGE", old_name, target_name, admin.full_name or admin.email)
        return

    if kind == "ANNUAL_WORK":
        result = await DB.get_pm_annual_work_collection().update_one(
            {"_id": ObjectId(ref_id), "owner_id": former_id}, {"$set": {"owner_id": target_id}},
        )
        if not result.matched_count:
            raise HTTPException(status_code=409, detail="연간 업무 담당자가 바뀌어 재배정할 수 없습니다.")
        return

    if kind == "PERSONAL_BOARD":
        raise HTTPException(status_code=409, detail="개인 게시판은 퇴사자 인계 대상이 아닙니다.")

    if kind == "BOARD_POST":
        if await _board_post_is_personal(ref_id):
            raise HTTPException(status_code=409, detail="개인 게시판 게시물은 퇴사자 인계 대상이 아닙니다.")
        result = await DB.get_board_posts_collection().update_one(
            {"_id": ObjectId(ref_id), "owner_id": record["former_user_id"]},
            {"$set": {"owner_id": str(target_id), "owner_name": target_name}},
        )
        if not result.matched_count:
            raise HTTPException(status_code=409, detail="게시물 책임자가 바뀌어 재배정할 수 없습니다.")
        return

    if kind in {"DRIVE_DOCUMENT", "DRIVE_FOLDER"}:
        collection = DB.get_db()["drive_documents" if kind == "DRIVE_DOCUMENT" else "drive_folders"]
        result = await collection.update_one(
            {"_id": ObjectId(ref_id), "owner_id": record["former_user_id"], "is_deleted": {"$ne": True}},
            {"$set": {
                "owner_id": str(target_id), "owner_name": target_name,
                "updated_at": datetime.now(timezone.utc),
            }, "$pull": {"editor_ids": record["former_user_id"]},
             "$unset": {f"editor_names.{record['former_user_id']}": ""}},
        )
        if not result.matched_count:
            raise HTTPException(status_code=409, detail="자료 소유자가 바뀌었거나 삭제되어 재배정할 수 없습니다.")
        return

    raise HTTPException(status_code=400, detail="지원하지 않는 업무 유형입니다.")


async def assign_item(departure_id: str, item_id: str, target_user_id: str, admin) -> dict:
    try:
        departure_oid = ObjectId(departure_id)
        target_oid = ObjectId(target_user_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="잘못된 사용자 또는 이력 ID입니다.") from exc

    archives = DB.get_departed_users_collection()
    record = await archives.find_one({"_id": departure_oid})
    if not record:
        raise HTTPException(status_code=404, detail="퇴사 이력을 찾을 수 없습니다.")
    if str(target_oid) == record["former_user_id"]:
        raise HTTPException(status_code=400, detail="퇴사자를 후임 담당자로 지정할 수 없습니다.")
    target = await DB.get_users_collection().find_one({"_id": target_oid, "is_blocked": {"$ne": True}})
    if not target:
        raise HTTPException(status_code=404, detail="사용 가능한 후임 회원을 찾을 수 없습니다.")

    item = next((entry for entry in record.get("items", []) if str(entry.get("id")) == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="인계 항목을 찾을 수 없습니다.")
    if item.get("state") != "PENDING" or not item.get("transferable", True):
        raise HTTPException(status_code=409, detail="이미 처리했거나 과거 이력으로 보관된 항목입니다.")

    item_match = {"id": item_id, "state": "PENDING"}
    claimed = await archives.update_one(
        {"_id": departure_oid, "items": {"$elemMatch": item_match}},
        {"$set": {"items.$[item].state": "PROCESSING"}},
        array_filters=[{"item.id": item_id, "item.state": "PENDING"}],
    )
    if not claimed.matched_count:
        raise HTTPException(status_code=409, detail="다른 관리자가 먼저 처리했습니다. 새로고침해 주세요.")

    try:
        await _apply_assignment(record, item, target, admin)
    except Exception:
        await archives.update_one(
            {"_id": departure_oid, "items": {"$elemMatch": {"id": item_id, "state": "PROCESSING"}}},
            {"$set": {"items.$[item].state": "PENDING"}},
            array_filters=[{"item.id": item_id, "item.state": "PROCESSING"}],
        )
        raise

    now = datetime.now(timezone.utc)
    await archives.update_one(
        {"_id": departure_oid, "items": {"$elemMatch": {"id": item_id, "state": "PROCESSING"}}},
        {"$set": {
            "items.$[item].state": "ASSIGNED",
            "items.$[item].assigned_user_id": str(target_oid),
            "items.$[item].assigned_user_name": target.get("full_name") or target.get("email"),
            "items.$[item].assigned_user_email": target.get("email"),
            "items.$[item].assigned_at": now,
            "items.$[item].assigned_by": admin.full_name or admin.email,
        }},
        array_filters=[{"item.id": item_id, "item.state": "PROCESSING"}],
    )
    return await get_departure(departure_id)


async def close_item(departure_id: str, item_id: str, reason: str, admin) -> dict:
    """Finish the handover decision without changing the source responsibility."""
    try:
        departure_oid = ObjectId(departure_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="잘못된 퇴사 이력 ID입니다.") from exc
    reason = reason.strip()
    if not reason or len(reason) > 500:
        raise HTTPException(status_code=400, detail="종결 사유를 1~500자로 입력해 주세요.")

    archives = DB.get_departed_users_collection()
    record = await archives.find_one({"_id": departure_oid, "status": "COMPLETE"})
    if not record:
        raise HTTPException(status_code=404, detail="퇴사 이력을 찾을 수 없습니다.")
    item = next((entry for entry in record.get("items", []) if str(entry.get("id")) == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="인계 항목을 찾을 수 없습니다.")
    if item.get("state") != "PENDING" or not item.get("transferable", True):
        raise HTTPException(status_code=409, detail="이미 처리했거나 과거 이력으로 보관된 항목입니다.")
    if item.get("kind") == "PERSONAL_BOARD" or (
        item.get("kind") == "BOARD_POST" and await _board_post_is_personal(item["reference_id"])
    ):
        raise HTTPException(status_code=409, detail="개인 게시물은 인계 대상이 아닙니다.")

    result = await archives.update_one(
        {"_id": departure_oid, "status": "COMPLETE", "items": {
            "$elemMatch": {"id": item_id, "state": "PENDING"},
        }},
        {"$set": {
            "items.$[item].state": "CLOSED",
            "items.$[item].close_reason": reason,
            "items.$[item].closed_at": datetime.now(timezone.utc),
            "items.$[item].closed_by_id": str(admin.id),
            "items.$[item].closed_by_name": admin.full_name or admin.email,
        }},
        array_filters=[{"item.id": item_id, "item.state": "PENDING"}],
    )
    if not result.matched_count:
        raise HTTPException(status_code=409, detail="다른 관리자가 먼저 처리했습니다. 새로고침해 주세요.")
    return await get_departure(departure_id)
