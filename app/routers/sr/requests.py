"""요청자용 SR API: 접수, 내 목록, 상세, 수정, 취소, 댓글."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query

from app.db.mongo import MongoClientManager
from app.models.user import UserPublic
from app.models.sr.service_request import (
    SRCreate, SRPatch, SROut, SRListItem, SRComment, SRCommentOut, SRHistoryOut,
)
from app.models.comment_reaction import CommentReactionToggle
from app.routers.auth import get_current_user
from app.services.sr.sr_service import (
    next_sr_number, get_sr_or_404, record_sr_history,
    record_status_history, record_due_date_history, sr_to_out, is_sr_requester,
)
from app.services.notification_service import create_notification, notify_users, get_sr_operator_ids
from app.services.mention_service import resolve_mentions, notify_mentions

router = APIRouter()


def _user_label(user: UserPublic) -> str:
    return user.full_name or user.email


def _validate_server_infra_detail(
    request_type: str,
    detail: dict | None,
    submit: bool,
    description: str | None = None,
) -> None:
    """VM 신청과 기존 서버/인프라 신청의 필수 조건을 API에서도 확인한다."""
    if not submit or request_type != "SERVER_INFRA" or not detail:
        return
    if detail.get("serverInfraApplicationType") == "LEGACY":
        required_fields = (
            ("targetServer", "대상 서버 / 시스템"),
            ("workType", "요청 작업 유형"),
            ("workDatetime", "작업 희망 일시"),
            ("serviceImpact", "서비스 영향 여부"),
        )
        for key, label in required_fields:
            if not str(detail.get(key) or "").strip():
                raise HTTPException(status_code=400, detail=f"{label}을(를) 입력해야 합니다.")
        if not str(description or "").strip():
            raise HTTPException(status_code=400, detail="요청 상세를 입력해야 합니다.")
        allowed_work_types = {"create", "restart", "disk", "firewall", "ssl", "deploy", "db", "log", "other"}
        if detail.get("workType") not in allowed_work_types:
            raise HTTPException(status_code=400, detail="요청 작업 유형을 선택해야 합니다.")
        if detail.get("serviceImpact") not in {"stop", "delay", "none"}:
            raise HTTPException(status_code=400, detail="서비스 영향 여부를 선택해야 합니다.")
        return
    if "serverInfraRequests" not in detail:
        return  # 마커가 없는 과거 요청도 기존 형식으로 계속 조회·수정할 수 있다.
    items = detail.get("serverInfraRequests")
    if not isinstance(items, list) or not items:
        raise HTTPException(status_code=400, detail="서버/인프라 신청 항목을 한 건 이상 입력해야 합니다.")
    allowed_kinds = {"new", "increase", "extend", "return"}
    allowed_environments = {"production", "development", "test"}
    for index, item in enumerate(items, start=1):
        prefix = f"{index}번 신청 항목: "
        if not isinstance(item, dict):
            raise HTTPException(status_code=400, detail=prefix + "신청 항목 형식이 올바르지 않습니다.")
        if item.get("requestKind") not in allowed_kinds:
            raise HTTPException(status_code=400, detail=prefix + "신청 구분을 선택해야 합니다.")
        if item.get("environment") not in allowed_environments:
            raise HTTPException(status_code=400, detail=prefix + "환경을 선택해야 합니다.")
        for key, label in (("serviceName", "서비스명"), ("purpose", "사용목적"), ("managerId", "담당자"), ("managerName", "담당자"), ("department", "담당 부서")):
            if not str(item.get(key) or "").strip():
                raise HTTPException(status_code=400, detail=prefix + label + "을(를) 입력해야 합니다.")
        kind = item["requestKind"]
        if kind == "new":
            period = item.get("usagePeriod")
            if period not in {"3months", "permanent"}:
                raise HTTPException(status_code=400, detail=prefix + "사용 기간을 선택해야 합니다.")
            if period == "permanent" and item["environment"] != "production":
                raise HTTPException(status_code=400, detail=prefix + "상시 사용은 운영 환경에서만 신청할 수 있습니다.")
        if kind == "extend":
            try:
                years = int(item.get("extensionYears", ""))
                datetime.strptime(str(item.get("existingExpiryDate", "")), "%Y-%m-%d")
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail=prefix + "연장 기간과 기존 만료일을 입력해야 합니다.")
            if years < 1 or years > 10:
                raise HTTPException(status_code=400, detail=prefix + "연장 기간은 1년 단위로 선택해야 합니다.")
        if kind in {"increase", "extend", "return"} and not str(item.get("targetVm") or "").strip():
            raise HTTPException(status_code=400, detail=prefix + "대상 VM명 또는 IP를 입력해야 합니다.")


# ── SR 접수 ──────────────────────────────────────────────────────────

@router.post("", response_model=SROut, status_code=201)
async def create_sr(
    body: SRCreate,
    current_user: UserPublic = Depends(get_current_user),
):
    _validate_server_infra_detail(body.request_type, body.type_detail, body.submit, body.description)
    if body.is_urgent and not body.urgent_reason:
        raise HTTPException(status_code=400, detail="긴급 요청은 긴급 사유를 입력해야 합니다.")

    now = datetime.now(timezone.utc)
    year = now.year
    sr_no = await next_sr_number(year)
    status = "SUBMITTED" if body.submit else "DRAFT"

    col = MongoClientManager.get_db()[MongoClientManager.SERVICE_REQUESTS]
    doc = {
        "sr_no": sr_no,
        "title": body.title,
        "status": status,
        "request_type": body.request_type,
        "requester_id": ObjectId(current_user.id),
        "requester_name": body.requester_name,
        "requester_department": body.requester_department,
        "requester_email": body.requester_email,
        "related_system": body.related_system,
        "related_menu": body.related_menu,
        "related_url": body.related_url,
        "background": body.background,
        "description": body.description,
        "purpose": body.purpose,
        "desired_due_date": body.desired_due_date,
        "desired_deploy_date": body.desired_deploy_date,
        "is_urgent": body.is_urgent,
        "urgent_reason": body.urgent_reason,
        "impact_scope": body.impact_scope,
        "priority": body.priority,
        "impact_if_not_processed": body.impact_if_not_processed,
        "compliance_related": body.compliance_related,
        "completion_criteria": body.completion_criteria,
        "reviewer_name": body.reviewer_name,
        "note": body.note,
        "attachments": [a.model_dump() for a in body.attachments],
        "type_detail": body.type_detail,
        # 검토/처리 필드 초기값
        "review_result": None,
        "reviewer_id": None,
        "reviewer_user_name": None,
        "reviewed_at": None,
        "review_comment": None,
        "reject_reason": None,
        "hold_reason": None,
        "pending_info_content": None,
        "assignee_id": None,
        "assignee_name": None,
        "planned_start_date": None,
        "planned_due_date": None,
        "actual_completed_at": None,
        "process_result": None,
        "deployed": False,
        "deployed_at": None,
        "requester_confirmed": False,
        "related_project_id": None,
        "related_issue_id": None,
        "converted_issue_id": None,
        "converted_task_id": None,
        "estimated_effort": None,
        "deployment_required": False,
        "security_review_required": False,
        # 메타
        "created_at": now,
        "created_by": _user_label(current_user),
        "updated_at": now,
        "updated_by": _user_label(current_user),
        "deleted_at": None,
    }
    result = await col.insert_one(doc)
    doc["_id"] = result.inserted_id

    await record_status_history(
        str(result.inserted_id), "", status, None, _user_label(current_user)
    )

    if status == "SUBMITTED":
        operator_ids = await get_sr_operator_ids()
        sr_id_str = str(result.inserted_id)
        sender = _user_label(current_user)
        await notify_users(
            user_ids=operator_ids,
            notification_type="REVIEW_REQUESTED",
            title="새 SR 접수",
            message=f"{sender}님이 SR을 접수했습니다: {body.title}",
            sender_user_id=str(current_user.id),
            sender_name=sender,
            target_type="SR",
            target_id=sr_id_str,
            target_url=f"/pm/sr/{sr_id_str}",
            dedup_key_prefix=f"sr_submit:{sr_id_str}",
        )

        from app.utils.mail_notify import send_sr_notification
        await send_sr_notification(doc, event="reviewed")

    return SROut(**sr_to_out(doc))


# ── 내 SR 목록 ────────────────────────────────────────────────────────

@router.get("/my", response_model=List[SRListItem])
async def list_my_srs(
    status: Optional[str] = Query(None),
    request_type: Optional[str] = Query(None),
    related_system: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    desired_due_date_from: Optional[str] = Query(None),
    desired_due_date_to: Optional[str] = Query(None),
    mine_only: bool = Query(False),
    current_user: UserPublic = Depends(get_current_user),
):
    col = MongoClientManager.get_db()[MongoClientManager.SERVICE_REQUESTS]
    requester_ids = [ObjectId(current_user.id)]
    team = (current_user.team or "").strip()
    if not mine_only and team:
        users_col = MongoClientManager.get_users_collection()
        team_users = await users_col.find(
            {"team": team, "is_blocked": {"$ne": True}}, {"_id": 1}
        ).to_list(None)
        requester_ids.extend(user["_id"] for user in team_users if user.get("_id"))
    q: dict = {
        "requester_id": {"$in": list(dict.fromkeys(requester_ids))},
        "deleted_at": None,
    }
    if status:
        q["status"] = status
    if request_type:
        q["request_type"] = request_type
    if related_system:
        q["related_system"] = {"$regex": related_system, "$options": "i"}
    if priority:
        q["priority"] = priority
    if desired_due_date_from or desired_due_date_to:
        dfilter: dict = {}
        if desired_due_date_from:
            dfilter["$gte"] = datetime.fromisoformat(desired_due_date_from)
        if desired_due_date_to:
            dfilter["$lte"] = datetime.fromisoformat(desired_due_date_to)
        q["desired_due_date"] = dfilter

    docs = await col.find(q).sort("created_at", -1).to_list(None)
    return [SRListItem(**sr_to_out(d)) for d in docs]


# ── SR 상세 ───────────────────────────────────────────────────────────

@router.get("/{sr_id}", response_model=SROut)
async def get_sr(
    sr_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    doc = await get_sr_or_404(sr_id)
    is_same_team = False
    team = (current_user.team or "").strip()
    if team and str(doc["requester_id"]) != current_user.id:
        requester = await MongoClientManager.get_users_collection().find_one(
            {"_id": doc["requester_id"], "is_blocked": {"$ne": True}}, {"team": 1}
        )
        is_same_team = bool(requester and (requester.get("team") or "").strip() == team)
    # 요청자는 본인 또는 같은 팀의 SR을 열람할 수 있다 (관리자/처리자는 예외).
    if (
        not current_user.is_admin
        and "sr_operator" not in (current_user.permissions or [])
        and "sr_manager" not in (current_user.permissions or [])
        and str(doc["requester_id"]) != current_user.id
        and not is_same_team
    ):
        raise HTTPException(status_code=403, detail="본인 또는 같은 팀의 SR만 조회할 수 있습니다.")
    return SROut(**sr_to_out(doc))


# ── SR 수정 (접수 전 또는 추가 확인 요청 상태) ─────────────────────────

@router.put("/{sr_id}", response_model=SROut)
async def update_sr(
    sr_id: str,
    body: SRPatch,
    current_user: UserPublic = Depends(get_current_user),
):
    doc = await get_sr_or_404(sr_id)

    # 본인 SR 확인
    if str(doc["requester_id"]) != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="본인의 SR만 수정할 수 있습니다.")

    if body.is_urgent is True and not body.urgent_reason and not doc.get("urgent_reason"):
        raise HTTPException(status_code=400, detail="긴급 요청은 긴급 사유를 입력해야 합니다.")

    now = datetime.now(timezone.utc)
    updates: dict = {"updated_at": now, "updated_by": _user_label(current_user)}

    # exclude_unset keeps explicitly supplied null values so optional fields
    # can be cleared and still receive a history entry.
    patch_data = body.model_dump(exclude_unset=True)
    do_submit = patch_data.pop("submit", None)

    _validate_server_infra_detail(
        patch_data.get("request_type", doc.get("request_type")),
        patch_data.get("type_detail", doc.get("type_detail")),
        bool(do_submit),
        patch_data.get("description", doc.get("description")),
    )

    for field, value in patch_data.items():
        old_val = doc.get(field)
        updates[field] = value
        if field != "desired_due_date" and old_val != value:
            await record_sr_history(sr_id, f"FIELD_CHANGE:{field}", str(old_val), str(value), _user_label(current_user))

    if do_submit:
        if doc["status"] == "DRAFT":
            updates["status"] = "SUBMITTED"
            await record_status_history(sr_id, "DRAFT", "SUBMITTED", None, _user_label(current_user))
        elif doc["status"] == "PENDING_INFO":
            updates["status"] = "SUBMITTED"
            await record_status_history(sr_id, "PENDING_INFO", "SUBMITTED", None, _user_label(current_user))

    # desired_due_date 변경은 sr_due_date_histories 에만 기록 (sr_histories 이중 기록 방지)
    if "desired_due_date" in patch_data and body.desired_due_date != doc.get("desired_due_date"):
        await record_due_date_history(
            sr_id, doc.get("desired_due_date"), body.desired_due_date,
            None, _user_label(current_user),
        )

    col = MongoClientManager.get_db()[MongoClientManager.SERVICE_REQUESTS]
    await col.update_one({"_id": ObjectId(sr_id)}, {"$set": updates})
    updated = await col.find_one({"_id": ObjectId(sr_id)})
    return SROut(**sr_to_out(updated))


# ── SR 취소 ───────────────────────────────────────────────────────────

@router.post("/{sr_id}/cancel", response_model=SROut)
async def cancel_sr(
    sr_id: str,
    reason: str = Query(..., description="취소 사유"),
    current_user: UserPublic = Depends(get_current_user),
):
    doc = await get_sr_or_404(sr_id)
    if str(doc["requester_id"]) != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="본인의 SR만 취소할 수 있습니다.")
    if doc["status"] in ("CLOSED", "CANCELLED"):
        raise HTTPException(status_code=400, detail="이미 종료된 SR입니다.")

    now = datetime.now(timezone.utc)
    col = MongoClientManager.get_db()[MongoClientManager.SERVICE_REQUESTS]
    await col.update_one(
        {"_id": ObjectId(sr_id)},
        {"$set": {"status": "CANCELLED", "updated_at": now, "updated_by": _user_label(current_user)}},
    )
    await record_status_history(sr_id, doc["status"], "CANCELLED", reason, _user_label(current_user))
    updated = await col.find_one({"_id": ObjectId(sr_id)})
    return SROut(**sr_to_out(updated))


# ── 댓글 ─────────────────────────────────────────────────────────────

@router.post("/{sr_id}/comments", response_model=SRCommentOut, status_code=201)
async def add_comment(
    sr_id: str,
    body: SRComment,
    current_user: UserPublic = Depends(get_current_user),
):
    doc = await get_sr_or_404(sr_id)

    # 요청자는 자신의 SR에만 댓글 가능, 내부 메모 불가
    is_internal_allowed = (
        current_user.is_admin
        or "sr_operator" in (current_user.permissions or [])
        or "sr_manager" in (current_user.permissions or [])
    )
    if body.is_internal and not is_internal_allowed:
        raise HTTPException(status_code=403, detail="내부 메모 작성 권한이 없습니다.")

    if (
        not is_internal_allowed
        and str(doc["requester_id"]) != current_user.id
    ):
        raise HTTPException(status_code=403, detail="댓글을 작성할 수 없습니다.")

    now = datetime.now(timezone.utc)
    col = MongoClientManager.get_db()[MongoClientManager.SR_COMMENTS]

    # 멘션 처리 — SR은 활성 사용자 전체 허용
    mentioned = await resolve_mentions(
        body.mentioned_user_ids,
        actor_id=str(current_user.id),
        allowed_user_ids=None,
    )

    comment_doc = {
        "sr_id": sr_id,
        "parent_id": body.parent_id,
        "writer_id": current_user.id,
        "writer_name": _user_label(current_user),
        "content": body.content,
        "is_internal": body.is_internal,
        "attachments": [a.model_dump() for a in body.attachments],
        "mentioned_users": [m.model_dump() for m in mentioned],
        "created_at": now,
        "updated_at": now,
        "deleted_at": None,
    }
    result = await col.insert_one(comment_doc)
    comment_id_str = str(result.inserted_id)
    comment_doc["_id"] = result.inserted_id
    comment_doc["id"] = comment_id_str

    sender = _user_label(current_user)
    target_url = f"/pm/sr/{sr_id}"
    preview = body.content[:40] + "…" if len(body.content) > 40 else body.content

    # 운영자→요청자 알림 (내부 메모는 요청자에게 미발송)
    requester_id = str(doc["requester_id"])
    if is_internal_allowed and not body.is_internal and requester_id != str(current_user.id):
        await create_notification(
            recipient_user_id=requester_id,
            notification_type="COMMENT_CREATED",
            title="SR 댓글",
            message=f"{sender}: {preview}",
            sender_user_id=str(current_user.id),
            sender_name=sender,
            target_type="SR",
            target_id=sr_id,
            target_url=target_url,
        )
    # 요청자→운영자 알림
    if not is_internal_allowed:
        operator_ids = await get_sr_operator_ids()
        for uid in set(operator_ids):
            if uid != str(current_user.id):
                await create_notification(
                    recipient_user_id=uid,
                    notification_type="COMMENT_CREATED",
                    title="SR 댓글",
                    message=f"{sender}: {preview}",
                    sender_user_id=str(current_user.id),
                    sender_name=sender,
                    target_type="SR",
                    target_id=sr_id,
                    target_url=target_url,
                )

    # 멘션 알림
    if mentioned:
        sr_title = doc.get("title", "")
        await notify_mentions(
            mentioned_users=mentioned,
            comment_id=comment_id_str,
            target_type="SR",
            target_id=sr_id,
            target_title=sr_title,
            actor_id=str(current_user.id),
            actor_name=sender,
            target_url=f"/pm/sr/{sr_id}?commentId={comment_id_str}",
        )

    return SRCommentOut(**comment_doc)


@router.get("/{sr_id}/comments", response_model=List[SRCommentOut])
async def list_comments(
    sr_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    await get_sr_or_404(sr_id)

    is_internal_allowed = (
        current_user.is_admin
        or "sr_operator" in (current_user.permissions or [])
        or "sr_manager" in (current_user.permissions or [])
    )
    col = MongoClientManager.get_db()[MongoClientManager.SR_COMMENTS]
    q: dict = {"sr_id": sr_id, "deleted_at": None}
    if not is_internal_allowed:
        q["is_internal"] = False

    docs = await col.find(q).sort("created_at", 1).to_list(None)
    result = []
    for d in docs:
        d["id"] = str(d.pop("_id"))
        result.append(SRCommentOut(**d))
    return result


@router.delete("/{sr_id}/comments/{comment_id}", status_code=204)
async def delete_comment(
    sr_id: str,
    comment_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    col = MongoClientManager.get_db()[MongoClientManager.SR_COMMENTS]
    result = await col.delete_one({
        "_id": ObjectId(comment_id), "sr_id": sr_id, "writer_id": current_user.id,
    })
    if result.deleted_count == 0:
        raise HTTPException(status_code=403, detail="댓글을 찾을 수 없거나 삭제 권한이 없습니다.")


# ── 댓글 이모티콘 반응 ─────────────────────────────────────────────────

ALLOWED_REACTION_EMOJIS = {"👍", "❤️", "😄", "🎉", "👀", "🙏", "✅"}


@router.post("/{sr_id}/comments/{comment_id}/reactions", response_model=SRCommentOut)
async def toggle_comment_reaction(
    sr_id: str,
    comment_id: str,
    body: CommentReactionToggle,
    current_user: UserPublic = Depends(get_current_user),
):
    if body.emoji not in ALLOWED_REACTION_EMOJIS:
        raise HTTPException(status_code=400, detail="지원하지 않는 이모티콘입니다.")

    col = MongoClientManager.get_db()[MongoClientManager.SR_COMMENTS]
    doc = await col.find_one({"_id": ObjectId(comment_id), "sr_id": sr_id})
    if not doc:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없습니다.")

    reactions: list[dict] = doc.get("reactions") or []
    uid = str(current_user.id)
    display_name = current_user.full_name or current_user.email

    group = next((r for r in reactions if r["emoji"] == body.emoji), None)
    if group is None:
        reactions.append({"emoji": body.emoji, "users": [{"user_id": uid, "display_name": display_name}]})
    elif any(u["user_id"] == uid for u in group["users"]):
        group["users"] = [u for u in group["users"] if u["user_id"] != uid]
        if not group["users"]:
            reactions = [r for r in reactions if r["emoji"] != body.emoji]
    else:
        group["users"].append({"user_id": uid, "display_name": display_name})

    d = await col.find_one_and_update(
        {"_id": ObjectId(comment_id)},
        {"$set": {"reactions": reactions}},
        return_document=True,
    )
    d["id"] = str(d.pop("_id"))
    return SRCommentOut(**d)


@router.get("/{sr_id}/history", response_model=List[SRHistoryOut])
async def list_history(
    sr_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    await get_sr_or_404(sr_id)
    db = MongoClientManager.get_db()

    status_col = db[MongoClientManager.SR_STATUS_HISTORIES]
    field_col  = db[MongoClientManager.SR_HISTORIES]

    result: List[SRHistoryOut] = []

    async for d in status_col.find({"sr_id": sr_id}):
        result.append(SRHistoryOut(
            id=str(d["_id"]),
            sr_id=sr_id,
            action_type="STATUS_CHANGE",
            before_value=d.get("previous_status"),
            after_value=d.get("new_status"),
            reason=d.get("reason"),
            process_result=d.get("process_result"),
            changed_by=d.get("changed_by", ""),
            changed_at=d["changed_at"],
        ))

    async for d in field_col.find({"sr_id": sr_id}):
        result.append(SRHistoryOut(
            id=str(d["_id"]),
            sr_id=sr_id,
            action_type=d.get("action_type", "FIELD_CHANGE"),
            before_value=d.get("before_value"),
            after_value=d.get("after_value"),
            changed_by=d.get("changed_by", ""),
            changed_at=d["changed_at"],
        ))

    # 희망 완료일은 별도 컬렉션에 저장되지만 통합 이력에도 표시한다.
    async for d in db[MongoClientManager.SR_DUE_DATE_HISTORIES].find({"sr_id": sr_id}):
        result.append(SRHistoryOut(
            id=str(d["_id"]), sr_id=sr_id,
            action_type="FIELD_CHANGE:desired_due_date",
            before_value=str(d["previous_due_date"]) if d.get("previous_due_date") else None,
            after_value=str(d["new_due_date"]) if d.get("new_due_date") else None,
            changed_by=d.get("changed_by", ""), changed_at=d["changed_at"],
        ))
    result.sort(key=lambda x: x.changed_at)
    return result
