"""Personal work scope, dashboard deadline ordering and combined filters."""
import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.routers.pm import dashboard


class Cursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, *args):
        return self

    def limit(self, count):
        self.docs = self.docs[:count]
        return self

    async def to_list(self, length):
        return [dict(doc) for doc in self.docs]


class DashboardMyWorkTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, records):
        user_id, other_id = ObjectId(), ObjectId()
        user = UserPublic(id=str(user_id), email='worker@example.com', permissions=['pm'])
        docs = [dict(_id=ObjectId(), assignee_id=user_id if owner == 'me' else other_id if owner == 'other' else None,
                     reporter_id=user_id, status=status, type=issue_type, marker=marker)
                for owner, status, marker, issue_type in records]
        queries = []

        def find(query):
            queries.append(query)
            return Cursor([doc for doc in docs if doc['assignee_id'] == query.get('assignee_id')
                           and doc['status'] not in query.get('status', {}).get('$nin', [])
                           and doc['type'] != query.get('type', {}).get('$ne')])

        async def enrich(doc):
            return {'id': str(doc['_id']), 'assignee_id': str(doc['assignee_id']), 'status': doc['status'], 'marker': doc['marker']}

        app = FastAPI()
        app.include_router(dashboard.router, prefix='/pm/dashboard')
        app.dependency_overrides[get_current_user] = lambda: user
        with patch.object(dashboard.MongoClientManager, 'get_pm_issues_collection', return_value=SimpleNamespace(find=find)), \
             patch.object(dashboard, 'enrich_issue', AsyncMock(side_effect=enrich)), \
             patch.object(dashboard, 'attach_linked_sr_info', AsyncMock()) as attach:
            async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
                response = await client.get('/pm/dashboard/my-issues', params={'assignee_id': str(other_id)})
            self.assertEqual(response.status_code, 200, response.text)
            attach.assert_awaited_once()
        return response.json(), queries, user_id

    async def test_only_current_assignee_open_issues_even_when_client_supplies_another_user(self):
        rows, queries, user_id = await self.exercise([
            ('me', 'TODO', 'mine', 'TASK'), ('me', 'IN_PROGRESS', 'working', 'STORY'),
            ('me', 'BACKLOG', 'backlog', 'TASK'), ('me', 'TODO', 'epic', 'EPIC'),
            ('me', 'DONE', 'done', 'TASK'), ('me', 'IMPLEMENTED', 'legacy', 'TASK'),
            ('other', 'IN_PROGRESS', 'reported-by-me', 'TASK'), (None, 'TODO', 'unassigned', 'TASK'),
        ])
        self.assertEqual([row['marker'] for row in rows], ['mine', 'working', 'backlog'])
        self.assertEqual(queries[0]['assignee_id'], user_id)
        self.assertEqual(queries[0]['type'], {'$ne': 'EPIC'})

    async def test_more_than_fifty_recent_issues_do_not_hide_older_work(self):
        rows, _, _ = await self.exercise([('me', 'TODO', str(i), 'TASK') for i in range(60)] + [('me', 'IN_PROGRESS', 'old-overdue', 'TASK')])
        self.assertEqual(len(rows), 61)
        self.assertEqual(rows[-1]['marker'], 'old-overdue')

    async def test_empty_assignment_returns_an_empty_list(self):
        rows, _, _ = await self.exercise([])
        self.assertEqual(rows, [])


@unittest.skipUnless(os.environ.get('WORK_DOCUMENT_TEST_MONGO') == '1', 'Disposable MongoDB only')
class DashboardDueDateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        manager = dashboard.MongoClientManager
        manager._client = None
        self.collection = manager.get_db()['test_dashboard_due_' + uuid4().hex]
        self.projects = manager.get_db()['test_dashboard_projects_' + uuid4().hex]
        self.project_id, self.second_project_id, self.private_project_id = ObjectId(), ObjectId(), ObjectId()
        await self.projects.insert_many([
            {'_id': self.project_id, 'name': '운영', 'key': 'OPS'},
            {'_id': self.second_project_id, 'name': '개발', 'key': 'DEV'},
            {'_id': self.private_project_id, 'name': '다른 사용자', 'key': 'PRIVATE'},
        ])
        self.user_id, self.other_id = ObjectId(), ObjectId()
        self.user = UserPublic(id=str(self.user_id), email='deadline@example.com', permissions=['pm'])
        self.now = datetime(2026, 11, 18, tzinfo=timezone.utc)
        self.enterContext(patch.object(manager, 'get_pm_issues_collection', return_value=self.collection))
        self.enterContext(patch.object(manager, 'get_pm_projects_collection', return_value=self.projects))
        self.enterContext(patch.object(manager, 'get_pm_project_members_collection',
                                      return_value=SimpleNamespace(find=lambda _: Cursor([{'project_id': self.project_id}]))))
        self.enterContext(patch.object(manager, 'get_pm_issue_history_collection',
                                      return_value=SimpleNamespace(find=lambda _: Cursor([]))))

        async def enrich(doc):
            return {**{key: str(value) if isinstance(value, ObjectId) else value
                       for key, value in doc.items() if key != '_id'}, 'id': str(doc['_id'])}

        self.enterContext(patch.object(dashboard, 'enrich_issue', AsyncMock(side_effect=enrich)))
        self.enterContext(patch.object(dashboard.TimeUtil, 'now_utc', return_value=self.now))

    async def asyncTearDown(self):
        await self.collection.drop()
        await self.projects.drop()
        dashboard.MongoClientManager.get_client().close()
        dashboard.MongoClientManager._client = None

    def issue(self, title, due_date=None, **extra):
        return {'title': title, 'assignee_id': self.user_id, 'reporter_id': self.other_id,
                'status': 'TODO', 'priority': 'MEDIUM', 'project_id': self.project_id,
                'due_date': due_date, 'updated_at': self.now, **extra}

    async def test_deadlines_are_selected_before_the_fifty_row_limit(self):
        records = [self.issue(f'future-{index}', self.now + timedelta(days=index + 1)) for index in range(60)]
        records += [self.issue('old-overdue', self.now - timedelta(days=30), updated_at=self.now - timedelta(days=60)),
                    self.issue('undated'), self.issue('closed', self.now - timedelta(days=40), status='DONE'),
                    self.issue('legacy-closed', self.now - timedelta(days=40), status='IMPLEMENTED'),
                    self.issue('someone-else', self.now - timedelta(days=40), assignee_id=self.other_id)]
        await self.collection.insert_many(records)
        result = await dashboard.get_dashboard(self.user)
        rows = result['my_issues']
        self.assertEqual(len(rows), 50)
        self.assertEqual([row['title'] for row in rows], ['old-overdue', *[f'future-{i}' for i in range(49)]])
        self.assertTrue(all('_undated' not in row for row in rows))

    async def test_both_sections_put_missing_deadlines_last_and_exclude_duplicate_issues(self):
        records = []
        for prefix, owner in [('assigned', self.user_id), ('reported', self.other_id)]:
            records.extend([
                self.issue(prefix + '-none', assignee_id=owner, reporter_id=self.user_id),
                self.issue(prefix + '-later', self.now + timedelta(days=5), assignee_id=owner, reporter_id=self.user_id),
                self.issue(prefix + '-soon', self.now, assignee_id=owner, reporter_id=self.user_id),
            ])
            missing = self.issue(prefix + '-missing', assignee_id=owner, reporter_id=self.user_id,
                                 updated_at=self.now - timedelta(days=1))
            missing.pop('due_date')
            records.append(missing)
        records.append(self.issue('reported-closed', self.now, assignee_id=self.other_id,
                                  reporter_id=self.user_id, status='DONE'))
        await self.collection.insert_many(records)
        result = await dashboard.get_dashboard(self.user)
        for key, prefix in [('my_issues', 'assigned'), ('reported_issues', 'reported')]:
            self.assertEqual([row['title'] for row in result[key]],
                             [prefix + suffix for suffix in ['-soon', '-later', '-none', '-missing']])

    async def test_equal_deadlines_keep_recently_updated_items_first_and_empty_is_valid(self):
        self.assertEqual((await dashboard.get_dashboard(self.user))['my_issues'], [])
        await self.collection.insert_many([
            self.issue('older', self.now, updated_at=self.now - timedelta(days=1)),
            self.issue('newer', self.now),
        ])
        self.assertEqual([row['title'] for row in (await dashboard.get_dashboard(self.user))['my_issues']],
                         ['newer', 'older'])

    async def test_combined_filters_run_before_limit_in_both_sections_and_can_be_reset(self):
        records = [self.issue(f'noise-{i}', self.now - timedelta(days=1)) for i in range(60)]
        matching = {'status': 'IN_PROGRESS', 'priority': 'HIGH', 'project_id': self.second_project_id}
        records += [
            self.issue('assigned-match', self.now, **matching),
            self.issue('reported-match', self.now, assignee_id=self.other_id, reporter_id=self.user_id, **matching),
            self.issue('wrong-project', self.now, **{**matching, 'project_id': self.project_id}),
            self.issue('wrong-status', self.now, **{**matching, 'status': 'TODO'}),
            self.issue('wrong-priority', self.now, **{**matching, 'priority': 'LOW'}),
            self.issue('wrong-date', self.now + timedelta(days=9), **matching),
            self.issue('not-my-work', self.now, assignee_id=self.other_id, **matching),
            self.issue('completed', self.now, **{**matching, 'status': 'DONE'}),
        ]
        await self.collection.insert_many(records)
        before = await dashboard.get_dashboard(self.user)
        self.assertEqual(len(before['my_issues']), 50)
        result = await dashboard.get_dashboard(self.user, project_id=str(self.second_project_id),
                                               status='IN_PROGRESS', priority='HIGH', due='week')
        self.assertEqual([r['title'] for r in result['my_issues']], ['assigned-match'])
        self.assertEqual([r['title'] for r in result['reported_issues']], ['reported-match'])
        after = await dashboard.get_dashboard(self.user)
        self.assertEqual(before, after)
        self.assertEqual(result['filter_projects'], before['filter_projects'])

    async def test_due_ranges_use_korean_midnight_and_include_null_or_missing_only_when_undated(self):
        start = self.now.replace(hour=15) - timedelta(days=1)  # 11/18 00:00 KST
        missing = self.issue('missing')
        missing.pop('due_date')
        await self.collection.insert_many([
            self.issue('overdue', start - timedelta(milliseconds=1)),
            self.issue('today-start', start),
            self.issue('today-end', start + timedelta(days=1, milliseconds=-1)),
            self.issue('tomorrow', start + timedelta(days=1)),
            self.issue('week-end', start + timedelta(days=7, milliseconds=-1)),
            self.issue('outside-week', start + timedelta(days=7)),
            self.issue('null'), missing,
        ])
        for due, expected in [
            ('overdue', ['overdue']), ('today', ['today-start', 'today-end']),
            ('week', ['today-start', 'today-end', 'tomorrow', 'week-end']), ('undated', ['null', 'missing']),
        ]:
            with self.subTest(due=due):
                result = await dashboard.get_dashboard(self.user, due=due)
                self.assertEqual([r['title'] for r in result['my_issues']], expected)

    async def test_project_options_include_unloaded_personal_work_but_not_other_users_projects(self):
        await self.collection.insert_many([
            *[self.issue(f'early-{i}', self.now) for i in range(60)],
            self.issue('beyond-limit', self.now + timedelta(days=30), project_id=self.second_project_id),
            self.issue('private', self.now, assignee_id=self.other_id, project_id=self.private_project_id),
        ])
        result = await dashboard.get_dashboard(self.user, priority='HIGHEST')
        self.assertEqual(result['my_issues'], [])
        self.assertEqual([p['key'] for p in result['filter_projects']], ['DEV', 'OPS'])
        self.assertEqual(result['project_stats'][0]['status_counts'], {'TODO': 60})

    async def test_http_filters_validate_input_and_preserve_current_user_scope(self):
        await self.collection.insert_many([
            self.issue('own', self.now),
            self.issue('private', self.now, assignee_id=self.other_id, project_id=self.private_project_id),
        ])
        app = FastAPI()
        app.include_router(dashboard.router, prefix='/pm/dashboard')
        app.dependency_overrides[get_current_user] = lambda: self.user
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            for params in [{'project_id': 'invalid'}, {'status': 'DONE'}, {'status': 'IMPLEMENTED'},
                           {'priority': 'INVALID'}, {'due': 'INVALID'}]:
                with self.subTest(params=params):
                    response = await client.get('/pm/dashboard', params=params)
                    self.assertEqual(response.status_code, 422, response.text)
            response = await client.get('/pm/dashboard', params={
                'project_id': str(self.private_project_id), 'assignee_id': str(self.other_id), 'due': 'today',
            })
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['my_issues'], [])
            self.assertEqual(response.json()['reported_issues'], [])
