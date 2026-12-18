from fastapi import APIRouter
from app.routers.sr import requests as sr_requests
from app.routers.sr import admin_requests as sr_admin
from app.routers.sr import uploads as sr_uploads

from app.routers.sr import deployments

router = APIRouter()
router.include_router(deployments.router, prefix="/sr-deployments", tags=["sr-deployments"])

router.include_router(sr_requests.router, prefix="/schedule/service-requests", tags=["sr-requests"])
router.include_router(sr_admin.router, prefix="/admin/schedule/service-requests", tags=["sr-admin"])
router.include_router(sr_uploads.router, prefix="/schedule/service-requests", tags=["sr-uploads"])
