# app/routers/auth.py
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Literal

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, ConfigDict

from app.db.mongo import MongoClientManager
from app.models.user import UserCreate, UserPublic, Token
from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_token,
)
from app.utils.ip import _get_client_ip
router = APIRouter()


class UserProfileUpdate(BaseModel):
    full_name: str | None = None
    employee_number: str | None = None
    host_pc_ip: str | None = None
    position: str | None = None
    extension: str | None = None

    model_config = ConfigDict(extra="forbid")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


async def get_user_by_email(email: str) -> Optional[dict]:
    users = MongoClientManager.get_users_collection()
    return await users.find_one({"email": email})


async def get_pending_by_email(email: str) -> Optional[dict]:
    pending = MongoClientManager.get_pending_users_collection()
    return await pending.find_one({"email": email})


async def authenticate_user(email: str, password: str) -> Optional[dict]:
    user = await get_user_by_email(email)
    if not user:
        return None
    if not verify_password(password, user["hashed_password"]):
        return None
    return user


async def get_current_user(
    request: Request,
    response: Response,
    token: str = Depends(oauth2_scheme),
) -> UserPublic:
    from app.utils.ip import is_internal_ip
    from app.utils.token_expiry import get_expire_minutes

    email = decode_token(token)
    if email is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="인증 정보를 확인할 수 없습니다.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await get_user_by_email(email)
    if user is None:
        raise HTTPException(status_code=401, detail="사용자를 찾을 수 없습니다.")

    internal = await is_internal_ip(request)
    is_background_poll = request.headers.get("X-Background-Poll") == "1"

    # 내부망: 활동(요청)이 있을 때마다 만료시간을 연장(슬라이딩 세션).
    # 이렇게 하면 계속 사용 중일 땐 로그인이 유지되고, ACCESS_TOKEN_EXPIRE_MINUTES(내부망) 동안
    # 아무 요청도 없어야만(=안 움직였을 때) 실제로 로그아웃된다.
    # 단, 백그라운드 폴링(X-Background-Poll)은 실제 사용자 활동이 아니므로 연장에서 제외.
    if internal and not is_background_poll:
        refreshed = create_access_token(
            subject=email,
            expires_delta=timedelta(minutes=await get_expire_minutes(is_external=False)),
        )
        response.headers["X-Refreshed-Token"] = refreshed

    return UserPublic(
        id=str(user["_id"]),
        email=user["email"],
        full_name=user.get("full_name"),
        team=user.get("team"),
        is_admin=bool(user.get("is_admin", False)),
        permissions=user.get("permissions", []),
        is_internal=internal,
        employee_number=user.get("employee_number"),
        host_pc_ip=user.get("host_pc_ip"),
        position=user.get("position"),
        extension=user.get("extension"),
    )


class RegisterPendingResponse(BaseModel):
    status: Literal["PENDING"]
    request_id: str
    message: str


@router.post(
    "/register",
    response_model=RegisterPendingResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def register(user: UserCreate):
    users = MongoClientManager.get_users_collection()
    pending = MongoClientManager.get_pending_users_collection()

    # 1) 이미 정식 가입된 이메일이면 거부
    existing = await users.find_one({"email": user.email})
    if existing:
        raise HTTPException(status_code=400, detail="이미 등록된 이메일입니다.")

    # 2) 이미 pending 신청이 있으면 상태에 따라 안내
    existing_pending = await pending.find_one({"email": user.email})
    if existing_pending:
        st = existing_pending.get("status", "PENDING")
        if st == "PENDING":
            raise HTTPException(
                status_code=400, detail="이미 관리자 승인 대기 중인 가입 신청입니다."
            )
        if st == "APPROVED":
            raise HTTPException(
                status_code=409,
                detail="승인은 완료되었지만 계정이 생성되지 않았습니다. 관리자에게 문의하세요.",
            )

    # reject 당한거면 해당 이메일로 다시 신청할 수 있도록 함

    doc = {
        "email": user.email,
        "full_name": user.full_name,
        "team": user.team,
        "hashed_password": hash_password(user.password),
        "status": "PENDING",
        "requested_at": datetime.now(timezone.utc),
        "reviewed_at": None,
        "reviewed_by": None,
        "reject_reason": None,
    }
    result = await pending.insert_one(doc)

    return RegisterPendingResponse(
        status="PENDING",
        request_id=str(result.inserted_id),
        message="가입 신청이 접수되었습니다. 관리자 승인을 기다려주세요.",
    )


@router.post("/login", response_model=Token)
async def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends()):
    email = form_data.username
    password = form_data.password

    client_ip = _get_client_ip(request)
    auth_logs = MongoClientManager.get_auth_logs_collection()
    now = datetime.now(timezone.utc)

    async def _log(actor: str, action: str, reason: str):
        await auth_logs.insert_one({
            "action": action,
            "changed_at": now,
            "changed_by": actor,
            "client_ip": client_ip,
            "diff": [{"path": "IP", "before": None, "after": client_ip},
                     {"path": "사유", "before": None, "after": reason}],
        })

    user = await authenticate_user(email, password)
    if user and user.get("is_blocked"):
        await _log(email, "LOGIN_FAILED", "차단된 계정")
        raise HTTPException(status_code=403, detail="차단된 계정입니다. 관리자에게 문의하세요.")
    if not user:
        p = await get_pending_by_email(email)
        if p:
            st = p.get("status", "PENDING")
            if st == "PENDING":
                await _log(email, "LOGIN_FAILED", "승인 대기 중")
                raise HTTPException(status_code=403, detail="관리자 승인 대기 중입니다.")
            if st == "REJECTED":
                reason = p.get("reject_reason")
                msg = "관리자에 의해 가입 신청이 거절되었습니다."
                if reason:
                    msg = f"{msg} (사유: {reason})"
                await _log(email, "LOGIN_FAILED", f"가입 거절됨: {reason or ''}")
                raise HTTPException(status_code=403, detail=msg)
        await _log(email, "LOGIN_FAILED", "이메일/비밀번호 불일치")
        raise HTTPException(status_code=400, detail="이메일 또는 비밀번호가 올바르지 않습니다.")

    users = MongoClientManager.get_users_collection()
    await users.update_one(
        {"_id": user["_id"]},
        {"$set": {"last_login_at": now}},
    )
    await auth_logs.insert_one({
        "action": "LOGIN",
        "changed_at": now,
        "changed_by": user["email"],
        "client_ip": client_ip,
        "diff": [{"path": "IP", "before": None, "after": client_ip}],
    })

    access_token = create_access_token(
        subject=user["email"],
        expires_delta=timedelta(minutes=await _expire_minutes_for(request)),
    )
    return Token(access_token=access_token)


async def _expire_minutes_for(request: Request) -> int:
    from app.utils.token_expiry import get_expire_minutes
    origin = request.headers.get("Origin", "")
    is_external_port = ":9001" in origin
    return await get_expire_minutes(is_external=is_external_port)


@router.post("/refresh", response_model=Token)
async def refresh_token(request: Request, token: str = Depends(oauth2_scheme)):
    """만료 임박 세션 연장용. 현재 유효한 토큰을 새 만료 시간의 토큰으로 재발급한다."""
    email = decode_token(token)
    if email is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="인증 정보를 확인할 수 없습니다.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = await get_user_by_email(email)
    if user is None:
        raise HTTPException(status_code=401, detail="사용자를 찾을 수 없습니다.")

    new_token = create_access_token(
        subject=email,
        expires_delta=timedelta(minutes=await _expire_minutes_for(request)),
    )
    return Token(access_token=new_token)


@router.get("/me", response_model=UserPublic)
async def read_me(current_user: UserPublic = Depends(get_current_user)):
    return current_user


@router.patch("/profile", response_model=UserPublic)
async def update_my_profile(
    body: UserProfileUpdate,
    current_user: UserPublic = Depends(get_current_user),
):
    users = MongoClientManager.get_users_collection()
    update: dict[str, str | None] = {}
    for field in body.model_fields_set:
        value = getattr(body, field)
        update[field] = value.strip() or None if value is not None else None

    if update:
        await users.update_one({"email": current_user.email}, {"$set": update})
    return current_user.model_copy(update=update)


@router.get("/home-ping", status_code=204)
async def home_ping(current_user: UserPublic = Depends(get_current_user)):
    """메인 페이지 방문 로깅용 (미들웨어가 VIEW 기록)"""
    return None


class PageViewRequest(BaseModel):
    path: str


@router.post("/page-view", status_code=204)
async def page_view(
    body: PageViewRequest,
    request: Request,
    current_user: UserPublic = Depends(get_current_user),
):
    """Record an actual browser navigation, independently of API data reads."""
    from app.middleware.activity_logger import record_navigation

    if not await record_navigation(body.path, current_user.email, _get_client_ip(request)):
        raise HTTPException(status_code=422, detail="기록할 수 없는 페이지입니다.")
    return None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class ColPreset(BaseModel):
    name: str
    cols: list[str]


class UserPrefs(BaseModel):
    asset_col_presets: list[ColPreset] = []
    dashboard_card_order: list[str] = []
    dashboard_card_sizes: dict[str, dict[str, int]] = {}


def _sanitize_card_sizes(raw: Any) -> dict[str, dict[str, int]]:
    """예전 버전(프리셋 문자열 'half'/'auto' 등)으로 저장된 값은 버리고,
    현재 스키마(w/h 정수)에 맞는 항목만 남긴다."""
    sizes: dict[str, dict[str, int]] = {}
    if not isinstance(raw, dict):
        return sizes
    for key, val in raw.items():
        if not isinstance(val, dict):
            continue
        w, h = val.get("w"), val.get("h")
        if isinstance(w, int) and isinstance(h, int):
            sizes[key] = {"w": w, "h": h}
    return sizes


@router.get("/prefs", response_model=UserPrefs)
async def get_prefs(current_user: UserPublic = Depends(get_current_user)):
    users = MongoClientManager.get_users_collection()
    doc = await users.find_one({"email": current_user.email}, {"prefs": 1})
    raw = (doc or {}).get("prefs", {})
    presets = raw.get("asset_col_presets", [])
    return UserPrefs(
        asset_col_presets=[ColPreset(**p) for p in presets],
        dashboard_card_order=raw.get("dashboard_card_order", []),
        dashboard_card_sizes=_sanitize_card_sizes(raw.get("dashboard_card_sizes", {})),
    )


@router.put("/prefs", response_model=UserPrefs)
async def save_prefs(
    body: UserPrefs,
    current_user: UserPublic = Depends(get_current_user),
):
    if len(body.asset_col_presets) > 3:
        raise HTTPException(status_code=400, detail="프리셋은 최대 3개까지 저장 가능합니다.")
    users = MongoClientManager.get_users_collection()
    await users.update_one(
        {"email": current_user.email},
        {"$set": {
            "prefs.asset_col_presets": [p.model_dump() for p in body.asset_col_presets],
            "prefs.dashboard_card_order": body.dashboard_card_order,
            "prefs.dashboard_card_sizes": body.dashboard_card_sizes,
        }},
    )
    return body



@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: ChangePasswordRequest,
    current_user: UserPublic = Depends(get_current_user),
):
    if len(body.new_password) < 6:
        raise HTTPException(status_code=400, detail="새 비밀번호는 6자 이상이어야 합니다.")

    users = MongoClientManager.get_users_collection()
    user = await get_user_by_email(current_user.email)
    if not user or not verify_password(body.current_password, user["hashed_password"]):
        raise HTTPException(status_code=400, detail="현재 비밀번호가 올바르지 않습니다.")

    await users.update_one(
        {"email": current_user.email},
        {"$set": {"hashed_password": hash_password(body.new_password)}}
    )


@router.get("/mention-search")
async def mention_search(
    q: str = Query("", max_length=50),
    limit: int = Query(15, ge=1, le=30),
    project_id: str | None = Query(None, description="지정 시 각 사용자의 해당 프로젝트 접근 권한 여부를 함께 반환"),
    current_user: UserPublic = Depends(get_current_user),
):
    """멘션용 사용자 검색. 인증된 사용자 전용."""
    users_col = MongoClientManager.get_users_collection()
    keyword = q.strip()
    if keyword:
        regex = {"$regex": keyword, "$options": "i"}
        base_filter: dict = {
            "$or": [{"full_name": regex}, {"email": regex}],
            "is_blocked": {"$ne": True},
        }
    else:
        base_filter = {"is_blocked": {"$ne": True}}

    docs = await users_col.find(
        base_filter,
        {"full_name": 1, "email": 1, "team": 1, "is_admin": 1},
    ).sort("full_name", 1).limit(limit).to_list(None)

    member_ids: set[str] | None = None
    if project_id:
        try:
            members_col = MongoClientManager.get_pm_project_members_collection()
            member_docs = await members_col.find(
                {"project_id": ObjectId(project_id)}, {"user_id": 1},
            ).to_list(None)
            member_ids = {str(m["user_id"]) for m in member_docs}
        except Exception:
            member_ids = set()

    items = []
    for d in docs:
        item = {
            "user_id": str(d["_id"]),
            "display_name": d.get("full_name") or d.get("email", ""),
            "team": d.get("team"),
            "email": d.get("email", ""),
        }
        if member_ids is not None:
            item["has_project_access"] = bool(d.get("is_admin")) or str(d["_id"]) in member_ids
        items.append(item)
    return {"items": items}
