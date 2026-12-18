"""
Middleware that logs selected page views and successful business mutations to
activity_logs. Page views are deduplicated with a 5-minute cooldown; mutations
are recorded for every successful request.
"""
import json
import logging
import re
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

from bson import ObjectId
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.security import decode_token
from app.db.mongo import MongoClientManager
from app.utils.ip import _get_client_ip

logger = logging.getLogger(__name__)


def _navigation_category(page_path: str) -> Optional[str]:
    """Allowlisted browser routes for explicit page-view audit entries."""
    if page_path == "/app":
        return "활동"
    if page_path.startswith("/pm/sr/"):
        return "SR"
    if page_path.startswith("/pm/"):
        return "스케줄 관리"
    if page_path.startswith("/spaces/"):
        return "인적자원 관리"
    if page_path.startswith("/job/") or page_path == "/pilot/tasks":
        return "작업 관리"
    if page_path.startswith("/board/"):
        return "게시판"
    if page_path == "/drive":
        return "협업관리"
    if page_path == "/admin/menus":
        return "메뉴 관리"
    if page_path.startswith("/admin/users") or page_path == "/admin/approvals" or page_path.startswith("/account/"):
        return "회원 관리"
    if page_path.startswith("/asset/"):
        return "자산 관리"
    if page_path.startswith("/inspection/"):
        return "서버실 점검"
    if page_path.startswith("/watch/"):
        return "당직 시간표"
    if page_path == "/admin/audit-log" or page_path == "/notifications":
        return "활동"
    if page_path.startswith("/admin/"):
        return "관리자 설정"
    return None


def _navigation_menu(page_path: str) -> str:
    """Human-readable location within a category, without exposing record IDs."""
    exact = {
        "/app": "대시보드",
        "/spaces/people": "인원 현황", "/spaces/rooms": "공간 관리",
        "/pm/dashboard": "대시보드", "/pm/projects": "프로젝트 목록",
        "/pm/organizations": "조직 목록", "/pm/work-status": "업무 현황",
        "/pm/recurring-issues": "반복 일감", "/pm/weekly-report": "주간 보고서",
        "/pm/monthly-report": "월간 보고서", "/pm/schedule/guide": "사용 안내",
        "/pm/sr/new": "SR 신청", "/pm/sr/my": "내 SR 목록",
        "/pm/sr/deployments": "배포 관리",
        "/pm/sr/manage": "SR 관리", "/pm/sr/guide": "SR 사용 안내",
        "/job/forms": "작업 문서", "/pilot/tasks": "작업 목록",
        "/watch/timetable": "당직 일정표", "/asset/list": "자산 목록",
        "/inspection/tasks": "서버 점검", "/inspection/monthly-reports": "점검 결과서",
        "/inspection/health-servers": "자원 점검",
        "/account/my-page": "마이페이지", "/account/settings": "계정 설정",
        "/admin/users": "회원 목록", "/admin/approvals": "가입 승인",
        "/admin/menus": "메뉴 권한", "/admin/audit-log": "오딧 로그",
        "/admin/notices": "공지 관리", "/admin/env": "환경 설정",
        "/admin/settings": "세션 설정", "/admin/theme": "테마 설정",
        "/notifications": "알림",
        "/drive": "문서 목록",
    }
    if page_path in exact:
        return exact[page_path]
    patterns = (
        (r"/spaces/rooms/[^/]+/plan", "공간 관리 > 배치도"),
        (r"/pm/projects/[^/]+/(board|backlog|sprints)", None),
        (r"/pm/projects/[^/]+", "프로젝트 상세"),
        (r"/pm/organizations/[^/]+", "조직 상세"),
        (r"/pm/(weekly-report|monthly-report)/[^/]+", "보고서 상세"),
        (r"/pm/sr/deployments/[^/]+", "배포 관리 > 회차 상세"),
        (r"/pm/sr/[^/]+/edit", "SR 수정"),
        (r"/pm/sr/[^/]+", "SR 상세"),
        (r"/job/forms/[^/]+", "작업 문서 상세"),
        (r"/board/[^/]+/post/[^/]+/history", "게시글 > 변경 이력"),
        (r"/board/[^/]+/post/[^/]+", "게시글 상세"),
        (r"/board/[^/]+/write", "게시글 작성"),
        (r"/board/[^/]+/edit/[^/]+", "게시글 수정"),
        (r"/board/[^/]+", "게시판 목록"),
        (r"/inspection/monthly-reports/[^/]+", "점검 결과서 상세"),
    )
    for pattern, label in patterns:
        match = re.fullmatch(pattern, page_path)
        if match:
            if pattern.startswith(r"/pm/projects/") and label is None:
                return "프로젝트 > " + {"board": "보드", "backlog": "백로그", "sprints": "스프린트"}[match.group(1)]
            return label or ""
    return "기타 화면"


async def record_navigation(page_path: str, email: str, client_ip: str) -> bool:
    category = _navigation_category(page_path)
    if not category:
        return False
    now = datetime.now(timezone.utc)
    await MongoClientManager.get_activity_logs_collection().insert_one({
        "action": "VIEW",
        "category": category,
        "asset_id": "",
        "source": f"NAVIGATE {page_path}",
        "changed_at": now,
        "changed_by": email,
        "client_ip": client_ip,
        "diff": [
            {"path": "페이지", "before": None, "after": category},
            {"path": "메뉴 위치", "before": None, "after": _navigation_menu(page_path)},
            {"path": "경로", "before": None, "after": page_path},
        ],
    })
    return True


def _business_category(path: str) -> Optional[str]:
    if re.match(r"^/drive(?:/|$)", path):
        return "협업관리"
    if re.match(r"^/(?:(?:admin/)?schedule/service-requests|sr-deployments)(?:/|$)", path):
        return "SR"
    if re.match(r"^/pm(?:/|$)", path):
        return "스케줄 관리"
    if re.match(r"^/watch(?:/|$)", path):
        return "당직 시간표"
    if re.match(r"^/(?:form-entries|form-templates|job|job-result|job-non-service)(?:/|$)", path):
        return "작업 관리"
    if re.match(r"^/(?:inspection|inspection-tasks|inspection-resources|monthly-inspection-reports|health-reports)(?:/|$)", path):
        return "서버실 점검"
    if re.match(r"^/boards(?:/|$)", path):
        return "게시판"
    if re.match(r"^/menus(?:/|$)", path):
        return "메뉴 관리"
    if re.match(r"^/admin/users(?:/|$)", path):
        return "회원 관리"
    if re.match(r"^/(?:assets|racks)(?:/|$)", path):
        return "자산 관리"
    if path in {"/auth/change-password", "/auth/prefs"}:
        return "회원 관리"
    if path == "/notifications/notice":
        return "관리자 설정"
    if re.match(r"^/spaces(?:/|$)", path):
        return "인적자원 관리"
    if re.match(r"^/(?:settings|env-categories|links|ddays|notices|branding)(?:/|$)", path):
        return "관리자 설정"
    return None


def _work_document_category(title: str | None) -> str:
    normalized = re.sub(r"\s+", "", title or "")
    if normalized.startswith("작업계획서(서비스외)") or normalized.startswith("작업계획서(비서비스)"):
        return "작업계획서(서비스외)"
    if normalized.startswith("작업계획서(서비스)"):
        return "작업계획서(서비스)"
    if normalized.startswith("작업결과서"):
        return "작업결과서"
    if normalized.startswith("반입신청서"):
        return "반입신청서"
    if normalized.startswith("장애보고서"):
        return "장애보고서"
    return title.strip() if title and title.strip() else "작업 관리"


async def _resolve_business_category(
    path: str,
    query_params: dict[str, str],
    payload: Any,
    fallback: Optional[str],
) -> Optional[str]:
    """Resolve a work-document request to its template-specific audit category."""
    if fallback != "작업 관리":
        return fallback

    template_id = query_params.get("template_id")
    if isinstance(payload, dict):
        template_id = payload.get("template_id") or template_id

    if not template_id:
        match = re.fullmatch(r"/form-templates/([^/]+)", path)
        if match:
            template_id = match.group(1)

    if not template_id:
        match = re.fullmatch(r"/form-entries/([^/]+)", path)
        if match and ObjectId.is_valid(match.group(1)):
            try:
                entry = await MongoClientManager.get_form_entries_collection().find_one(
                    {"_id": ObjectId(match.group(1))}, {"template_id": 1}
                )
                template_id = entry.get("template_id") if entry else None
            except Exception:
                logger.debug("작업 문서 감사 로그의 템플릿 조회 실패", exc_info=True)

    if not template_id or not ObjectId.is_valid(str(template_id)):
        return fallback

    try:
        template = await MongoClientManager.get_form_templates_collection().find_one(
            {"_id": ObjectId(str(template_id))}, {"title": 1}
        )
        return _work_document_category(template.get("title") if template else None)
    except Exception:
        logger.debug("작업 문서 감사 로그의 템플릿 분류 실패", exc_info=True)
        return fallback

# Only log the list-level GET, not individual resource fetches.
# Returns (page_name) or None.
def _match_page(path: str, query_params: dict) -> Optional[str]:
    # 자산 목록: GET /assets  (no extra path segments = list endpoint)
    if re.match(r"^/assets$", path):
        cat = query_params.get("category", "서버")
        return {
            "서버":          "서버 자산",
            "네트워크":      "네트워크 자산",
            "스토리지":      "스토리지 자산",
            "소프트웨어":    "소프트웨어 자산",
            "정보보호시스템": "정보보호시스템 자산",
            "DBMS":          "DBMS 자산",
            "VMware":        "VMware 자산",
        }.get(cat, "자산 목록")

    # The dashboard also reads /watch to render the upcoming-duty card. The
    # timetable page sends include_deleted explicitly, so use that marker to
    # avoid recording a dashboard data fetch as a timetable page visit.
    if re.match(r"^/watch$", path) and "include_deleted" in query_params:
        return "당직 시간표"

    _RULES: list[tuple[re.Pattern, str]] = [
        (re.compile(r"^/auth/home-ping$"),          "메인 페이지"),
        (re.compile(r"^/admin/audit-log/ping$"),    "Audit Log"),
        (re.compile(r"^/spaces$"),                  "인적자원 관리"),
        (re.compile(r"^/racks$"),                   "랙 자산"),
        (re.compile(r"^/form-entries$"),           "작업 관리"),
        (re.compile(r"^/form-templates$"),         "작업 관리"),
        (re.compile(r"^/(?:job|job-result|job-non-service)$"), "작업 관리"),
        (re.compile(r"^/(?:inspection|inspection-tasks|inspection-resources|monthly-inspection-reports|health-reports)$"), "서버실 점검"),
        (re.compile(r"^/inspection$"),             "서버실 점검"),
        (re.compile(r"^/boards$"),                 "게시판"),
        (re.compile(r"^/boards/[^/]+/posts$"),     "게시판"),
        (re.compile(r"^/menus$"),                  "메뉴 관리"),
        (re.compile(r"^/admin/users(?:/pending)?$"), "회원 관리"),
        (re.compile(r"^/admin/audit-log$"),        "Audit Log"),
        (re.compile(r"^/admin/users$"),            "회원 관리"),
    ]
    for pattern, name in _RULES:
        if pattern.match(path):
            return name
    return None


# Dedup cache: (email, page) -> last logged datetime
_cache: dict[tuple[str, str], datetime] = {}
_COOLDOWN = timedelta(minutes=5)

_SENSITIVE_KEY_PARTS = (
    "password", "passwd", "token", "secret", "authorization", "api_key", "access_key",
)


def _audit_value(value: Any, key: str = "", depth: int = 0) -> Any:
    """Return a bounded, non-sensitive representation for an audit diff."""
    key_lower = key.casefold()
    if any(part in key_lower for part in _SENSITIVE_KEY_PARTS):
        return "[REDACTED]"
    if depth >= 3:
        return "[…]"
    if isinstance(value, dict):
        items = list(value.items())[:30]
        result = {str(k): _audit_value(v, str(k), depth + 1) for k, v in items}
        if len(value) > len(items):
            result["…"] = f"{len(value) - len(items)}개 항목 생략"
        return result
    if isinstance(value, list):
        values = [_audit_value(v, key, depth + 1) for v in value[:20]]
        if len(value) > len(values):
            values.append(f"… {len(value) - len(values)}개 항목 생략")
        return values
    if isinstance(value, str) and len(value) > 1000:
        return f"{value[:1000]}… (이하 생략)"
    return value


def _payload_diff(payload: Any, query_params: dict[str, str]) -> list[dict[str, Any]]:
    diff: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            diff.append({
                "path": f"입력.{key}",
                "before": None,
                "after": _audit_value(value, str(key)),
            })
    elif payload is not None:
        diff.append({"path": "입력", "before": None, "after": _audit_value(payload)})

    for key, value in query_params.items():
        if isinstance(payload, dict) and key in payload:
            continue
        diff.append({
            "path": f"쿼리.{key}",
            "before": None,
            "after": _audit_value(value, key),
        })
    return diff


def _extract_token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    return None


class ActivityLoggerMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path.rstrip("/") or "/"
        category = _business_category(path)
        work_document_export = path == "/form-entries/export-document" or bool(
            re.fullmatch(r"/form-entries/[a-fA-F0-9]{24}/export-history", path)
        )
        mutation = category and request.method in {"POST", "PUT", "PATCH", "DELETE"} and not work_document_export

        # Read JSON before the downstream handler and replay the same bytes so
        # FastAPI can parse the request normally. Multipart uploads are left
        # untouched; their audit entry still includes the route and query data.
        payload: Any = None
        if mutation and request.headers.get("content-type", "").split(";", 1)[0].lower() == "application/json":
            try:
                raw_body = await request.body()
                if raw_body:
                    try:
                        payload = json.loads(raw_body)
                    except (TypeError, ValueError):
                        payload = None

                    body_sent = False

                    async def receive() -> dict[str, Any]:
                        nonlocal body_sent
                        if body_sent:
                            return {"type": "http.request", "body": b"", "more_body": False}
                        body_sent = True
                        return {"type": "http.request", "body": raw_body, "more_body": False}

                    request = Request(request.scope, receive)
            except Exception:
                logger.exception("감사 로그 요청 본문 확인 실패: %s %s", request.method, path)

        response = await call_next(request)

        if not 200 <= response.status_code < 300:
            return response

        query_params = dict(request.query_params)
        category = await _resolve_business_category(path, query_params, payload, category)
        # API GETs are also used for sidebar data, background refreshes, and
        # linked records. Browser navigation is logged explicitly instead.
        page = _match_page(path, query_params) if request.method == "GET" and path in {
            "/auth/home-ping", "/admin/audit-log/ping",
        } else None
        if mutation:
            page = category
        if not page:
            return response

        token = _extract_token(request)
        if not token:
            return response

        email = decode_token(token)
        if not email:
            return response

        now = datetime.now(timezone.utc)
        key = (email, path if category else page)
        last = _cache.get(key)
        # home-ping is an explicit navigation event from the shell. Record
        # each one so returning to the main page is visible in the audit log;
        # background/list page reads keep the normal cooldown.
        if path not in {"/auth/home-ping", "/admin/audit-log/ping"} and not mutation and last and (now - last) < _COOLDOWN:
            return response

        try:
            col = MongoClientManager.get_activity_logs_collection()
            action = "VIEW"
            if mutation:
                action = "DELETE" if request.method == "DELETE" else (
                    "CREATE" if response.status_code == 201 else "UPDATE"
                )
            route = request.scope.get("route")
            diff = [
                {"path": "페이지", "before": None, "after": page},
                {"path": "동작", "before": None, "after": getattr(route, "name", request.method)},
            ]
            if mutation:
                diff.extend(_payload_diff(payload, query_params))
                # Server-provided identity survives hard deletion and is shown first.
                diff = getattr(request.state, "audit_diff", []) + diff
            await col.insert_one({
                "action": action,
                "category": category or "활동",
                "asset_id": next((str(v) for k, v in reversed(list(request.path_params.items())) if k.endswith("_id") or (category == "인적자원 관리" and k == "ident")), ""),
                "source": f"{request.method} {path}",
                "changed_at": now,
                "changed_by": email,
                "client_ip": _get_client_ip(request),
                "diff": diff,
            })
            if not mutation:
                _cache[key] = now
        except Exception:
            logger.exception("활동 감사 로그 저장 실패: %s %s", request.method, path)

        return response
