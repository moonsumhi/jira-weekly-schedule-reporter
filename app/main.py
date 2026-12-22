import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager, suppress

logging.basicConfig(level=logging.INFO)

from fastapi import FastAPI
from fastapi.openapi.docs import (
    get_redoc_html,
    get_swagger_ui_html,
    get_swagger_ui_oauth2_redirect_html,
)
from fastapi.staticfiles import StaticFiles
import uvicorn
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request

# 서버 시작 시각을 Build ID로 사용 (rebuild 감지용)
BUILD_ID = str(int(time.time()))

from app.routers import health, auth, admin, assets, watch, job, job_result, job_non_service, test, form_templates, form_entries, menus, boards, notices, health_reports, health_actions, links, ddays, calendar as calendar_router, env_categories, attachments, racks, integrations
from app.routers import asset_work_history
from app.routers import work_document_presets
from app.routers import inspection_resources
from app.routers import settings as settings_router
from app.routers import branding as branding_router
from app.routers import pm as pm_router
from app.routers import sr as sr_router
from app.routers import notifications as notifications_router
from app.routers import drive as drive_router
from app.routers import drive_sheets as drive_sheets_router
from app.routers import drive_excel as drive_excel_router

from app.core.config import settings
from app.db.mongo import MongoClientManager
from app.db.startup import run_startup
from app.routers import spaces
from app.services.delayed_digest_service import DelayedDigestService
from app.services.recurring_issue_scheduler import RecurringIssueScheduler
from app.routers import inspection_tasks, monthly_inspection_reports
from app.services.inspection_scheduler import InspectionScheduler
from app.services.monthly_report_scheduler import MonthlyReportScheduler
from app.middleware.activity_logger import ActivityLoggerMiddleware
from app.services.sr.deployment_results import retry_pending


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ---- startup ----
    MongoClientManager.init_client()
    await run_startup()

    digest_service = None
    if settings.DELAYED_DIGEST_ENABLED:
        digest_service = DelayedDigestService()
        digest_service.start()
        logging.getLogger(__name__).info("DelayedDigestService started")

    recurring_scheduler = RecurringIssueScheduler()
    recurring_scheduler.start()
    inspection_scheduler = InspectionScheduler()
    inspection_scheduler.start()
    monthly_report_scheduler = MonthlyReportScheduler()
    monthly_report_scheduler.start()
    deployment_retries = asyncio.create_task(retry_pending())

    yield

    # ---- shutdown ----
    if digest_service:
        digest_service.stop()
    recurring_scheduler.stop()
    inspection_scheduler.stop()
    monthly_report_scheduler.stop()
    deployment_retries.cancel()
    with suppress(asyncio.CancelledError):
        await deployment_retries
    await MongoClientManager.close_client()


class BuildIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Build-Id"] = BUILD_ID
        return response


_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# 외부 접속이어도 허용할 경로 프리픽스 (로그인/회원가입/비밀번호변경/설정저장)
_INTERNAL_EXEMPT = ("/auth/login", "/auth/register", "/auth/change-password", "/auth/prefs", "/auth/refresh", "/health/", "/notifications/")


class ExternalReadOnlyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method in _WRITE_METHODS:
            path = request.url.path
            if not any(path.startswith(p) for p in _INTERNAL_EXEMPT):
                from app.utils.ip import is_internal_ip
                if not await is_internal_ip(request):
                    from starlette.responses import JSONResponse
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "내부 접속에서만 사용할 수 있습니다."},
                    )
        return await call_next(request)


# 기본 /docs·/redoc은 CDN(jsdelivr)에서 JS를 불러오므로 내부망(오프라인)에서 깨진다.
# → 아래에서 정적 파일을 직접 서빙하는 커스텀 라우트로 대체한다.
app = FastAPI(
    title="ATOM Backoffice API",
    version="1.3.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)

_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")


@app.get("/docs", include_in_schema=False)
async def custom_swagger_ui_html():
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=f"{app.title} - Swagger UI",
        oauth2_redirect_url=app.swagger_ui_oauth2_redirect_url,
        swagger_js_url="/static/swagger/swagger-ui-bundle.js",
        swagger_css_url="/static/swagger/swagger-ui.css",
        swagger_favicon_url="/static/swagger/favicon.png",
    )


@app.get(app.swagger_ui_oauth2_redirect_url, include_in_schema=False)
async def swagger_ui_redirect():
    return get_swagger_ui_oauth2_redirect_html()


@app.get("/redoc", include_in_schema=False)
async def custom_redoc_html():
    return get_redoc_html(
        openapi_url=app.openapi_url,
        title=f"{app.title} - ReDoc",
        redoc_js_url="/static/swagger/redoc.standalone.js",
        redoc_favicon_url="/static/swagger/favicon.png",
    )

app.add_middleware(BuildIdMiddleware)
app.add_middleware(ExternalReadOnlyMiddleware)
app.add_middleware(ActivityLoggerMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=r"https://.*\.trycloudflare\.com",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Build-Id", "X-Refreshed-Token"],
)
app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(admin.router, prefix="/admin", tags=["admin"])
app.include_router(health.router, prefix="/health", tags=["health"])
app.include_router(assets.router, prefix="/assets", tags=["assets"])
app.include_router(asset_work_history.router, prefix="/assets", tags=["assets"])
app.include_router(racks.router, prefix="/racks", tags=["racks"])
app.include_router(spaces.router, prefix="/spaces", tags=["spaces"])
app.include_router(watch.router, prefix="/watch", tags=["watch"])
app.include_router(job.router, prefix="/job", tags=["job"])
app.include_router(job_result.router, prefix="/job-result", tags=["job-result"])
app.include_router(job_non_service.router, prefix="/job-non-service", tags=["job-non-service"])
app.include_router(test.router, prefix="/test", tags=["test"])
app.include_router(form_templates.router, prefix="/form-templates", tags=["form-templates"])
app.include_router(form_entries.router, prefix="/form-entries", tags=["form-entries"])
app.include_router(work_document_presets.router, prefix="/work-document-presets", tags=["work-document-presets"])
app.include_router(menus.router, prefix="/menus", tags=["menus"])
app.include_router(boards.router, prefix="/boards", tags=["boards"])
app.include_router(drive_router.router, prefix="/drive", tags=["drive"])
app.include_router(drive_sheets_router.router, prefix="/drive", tags=["drive-sheets"])
app.include_router(drive_excel_router.router, prefix="/drive", tags=["drive-excel"])
app.include_router(notices.router, prefix="/notices", tags=["notices"])
app.include_router(health_reports.router, prefix="/health-reports", tags=["health-reports"])
app.include_router(inspection_tasks.router, prefix="/inspection-tasks", tags=["inspection-tasks"])
app.include_router(inspection_resources.router, prefix="/inspection-resources", tags=["inspection-resources"])
app.include_router(monthly_inspection_reports.router, prefix="/monthly-inspection-reports", tags=["monthly-inspection-reports"])
app.include_router(health_actions.router, prefix="/health-reports", tags=["health-actions"])
app.include_router(settings_router.router, prefix="/settings", tags=["settings"])
app.include_router(branding_router.router, prefix="/branding", tags=["branding"])
app.include_router(links.router, prefix="/links", tags=["links"])
app.include_router(ddays.router, prefix="/ddays", tags=["ddays"])
app.include_router(env_categories.router, prefix="/env-categories", tags=["env-categories"])
app.include_router(integrations.router, prefix="/integrations/v1", tags=["integrations"])
app.include_router(attachments.router, prefix="/attachments", tags=["attachments"])
app.include_router(calendar_router.router, prefix="/calendar", tags=["calendar"])
app.include_router(pm_router.router,              prefix="/pm",            tags=["pm"])
app.include_router(sr_router.router,                                         tags=["sr"])
app.include_router(notifications_router.router,  prefix="/notifications",  tags=["notifications"])

_UPLOAD_DIR = "/app/uploads"
os.makedirs(_UPLOAD_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=_UPLOAD_DIR), name="uploads")

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app", host=os.getenv("APP_HOST", "127.0.0.1"), port=8000, reload=False
    )
