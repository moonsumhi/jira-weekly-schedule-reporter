"""Background data requests must not appear as visits to other menus."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from bson import ObjectId

from app.db.mongo import MongoClientManager
from app.middleware import activity_logger
from app.models.user import UserPublic
from app.routers import auth


class AuditVisiblePageTests(unittest.IsolatedAsyncioTestCase):
    async def test_background_reads_are_not_logged_as_menu_visits(self):
        activity_logger._cache.clear()
        app = FastAPI()

        @app.get('/spaces')
        def spaces():
            return {}

        @app.get('/menus')
        def menus():
            return []

        @app.get('/boards')
        def boards():
            return []

        @app.get('/form-templates')
        def templates():
            return []

        @app.get('/pm/projects')
        def projects():
            return []

        @app.get('/sr-deployments')
        @app.get('/schedule/service-requests')
        def service_requests():
            return []

        @app.post('/menus')
        def create_menu():
            return {}

        app.include_router(auth.router, prefix='/auth')
        user = UserPublic(id=str(ObjectId()), email='user@example.com', is_admin=False)
        app.dependency_overrides[auth.get_current_user] = lambda: user
        app.add_middleware(activity_logger.ActivityLoggerMiddleware)
        logs = SimpleNamespace(insert_one=AsyncMock())
        with patch.object(MongoClientManager, 'get_activity_logs_collection', return_value=logs), \
             patch.object(activity_logger, 'decode_token', return_value='user@example.com'):
            async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test',
                                   headers={'Authorization': 'Bearer test', 'X-Real-IP': '203.0.113.40'}) as client:
                for path in ('/menus', '/boards', '/form-templates', '/spaces'):
                    response = await client.get(path)
                    self.assertEqual(response.status_code, 200)
                self.assertEqual((await client.post('/auth/page-view', json={'path': '/spaces/people'})).status_code, 204)
                for path in ('/pm/projects', '/schedule/service-requests', '/sr-deployments'):
                    response = await client.get(path)
                    self.assertEqual(response.status_code, 200)
                self.assertEqual((await client.post('/auth/page-view', json={'path': '/pm/sr/my'})).status_code, 204)
                self.assertEqual((await client.post('/auth/page-view', json={'path': '/not-a-page'})).status_code, 422)
                response = await client.post('/menus')
                self.assertEqual(response.status_code, 200)

        entries = [call.args[0] for call in logs.insert_one.await_args_list]
        self.assertEqual([(entry['category'], entry['action']) for entry in entries], [
            ('인적자원 관리', 'VIEW'), ('SR', 'VIEW'), ('메뉴 관리', 'UPDATE'),
        ])
        self.assertEqual(entries[0]['diff'][1]['after'], '인원 현황')
        self.assertEqual(entries[1]['diff'][1]['after'], '내 SR 목록')
        self.assertEqual([entry['client_ip'] for entry in entries], ['203.0.113.40'] * 3)

    def test_project_submenu_is_named_without_record_id(self):
        self.assertEqual(activity_logger._navigation_menu('/pm/projects/abc/board'), '프로젝트 > 보드')
        self.assertEqual(activity_logger._navigation_menu('/pm/projects/abc/backlog'), '프로젝트 > 백로그')
        self.assertEqual(activity_logger._navigation_menu('/pm/projects/abc/sprints'), '프로젝트 > 스프린트')

    def test_deployment_audit_category_and_menu(self):
        self.assertEqual(activity_logger._business_category('/sr-deployments/2026-12-2'), 'SR')
        self.assertEqual(activity_logger._navigation_menu('/pm/sr/deployments'), '배포 관리')
        self.assertEqual(activity_logger._navigation_menu('/pm/sr/deployments/2026-12-2'), '배포 관리 > 회차 상세')
