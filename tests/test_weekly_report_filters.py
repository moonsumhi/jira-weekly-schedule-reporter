"""Weekly report list/export share scoped text search and inclusive period filters."""
import io
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import openpyxl
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.db.mongo import MongoClientManager
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.routers.pm import weekly_reports


@unittest.skipUnless(os.environ.get('WORK_DOCUMENT_TEST_MONGO') == '1', 'Disposable MongoDB only')
class WeeklyReportFilterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        MongoClientManager._client = None
        self.collection = MongoClientManager.get_db()['test_weekly_filters_' + uuid4().hex]
        self.user = UserPublic(id=str(ObjectId()), email='report@example.com', permissions=['pm'])
        self.enterContext(patch.object(MongoClientManager, 'get_pm_weekly_reports_collection', return_value=self.collection))
        self.enterContext(patch.object(weekly_reports, '_user_name', AsyncMock(return_value='보고 담당자')))
        self.app = FastAPI()
        self.app.include_router(weekly_reports.router, prefix='/pm/weekly-reports')
        self.app.dependency_overrides[get_current_user] = lambda: self.user
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url='http://test')
        self.records = [
            self.report('시설 [점검] Alpha', 2026, 46, '2026-11-09', '2026-11-15', 'DRAFT'),
            self.report('운영 점검 Alpha', 2026, 47, '2026-11-16', '2026-11-22', 'REVIEWING'),
            self.report('운영 점검 Beta', 2026, 48, '2026-11-23', '2026-11-29', 'CONFIRMED'),
            self.report('전환 계획', 2026, 49, '2026-11-30', '2026-12-06', 'DRAFT'),
            self.report('연말 보고', 2026, 53, '2026-12-28', '2027-01-03', 'DRAFT'),
            self.report('연초 보고', 2027, 1, '2027-01-04', '2027-01-10', 'DRAFT'),
            self.report('기존 보고', 2026, 46, '2026-11-09', '2026-11-15', 'DRAFT'),
            self.report('삭제된 점검 Alpha', 2026, 47, '2026-11-16', '2026-11-22', 'REVIEWING'),
        ]
        self.records[-2].pop('status')
        self.records[-1]['deleted_at'] = datetime.now(timezone.utc)
        await self.collection.insert_many(self.records)

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.collection.drop()
        MongoClientManager.get_client().close()
        MongoClientManager._client = None

    def report(self, title, year, week, start, end, status):
        now = datetime.now(timezone.utc)
        return {
            'title': title, 'report_year': year, 'report_week': week,
            'start_date': datetime.fromisoformat(start).replace(tzinfo=timezone.utc),
            'end_date': datetime.fromisoformat(end).replace(tzinfo=timezone.utc),
            'status': status, 'created_by': ObjectId(self.user.id), 'created_at': now, 'updated_at': now,
            'stats': {}, 'deleted_at': None,
        }

    async def rows(self, params=None):
        response = await self.client.get('/pm/weekly-reports', params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def titles(self, params=None):
        return [row['title'] for row in await self.rows(params)]

    async def set_content(self, index, **fields):
        await self.collection.update_one({'_id': self.records[index]['_id']}, {'$set': fields})

    def manual_item(self, section='MAIN_AGENDA', **fields):
        now = datetime.now(timezone.utc)
        return {'_id': ObjectId(), 'section': section, 'title': '수기 항목',
                'created_by': ObjectId(self.user.id), 'created_at': now, 'updated_at': now, **fields}

    def work_item(self, **fields):
        return {'issue_id': str(ObjectId()), 'issue_number': 1, 'title': '집계 업무', 'type': 'TASK',
                'project_id': str(ObjectId()), 'project_name': '운영', 'status': 'IN_PROGRESS',
                'priority': 'MEDIUM', **fields}

    def sr_item(self, **fields):
        return {'sr_no': 'SR-2026-0001', 'title': '서비스 요청', 'status': 'SUBMITTED',
                'status_label': '접수', 'request_type': 'OTHER', 'request_type_label': '기타',
                'requester_name': '요청자', 'requester_department': '운영',
                'created_at': datetime.now(timezone.utc), **fields}

    async def test_default_scope_order_and_independent_year_week_filters(self):
        rows = await self.rows()
        self.assertEqual(len(rows), 7)
        periods = [(r['report_year'], r['report_week']) for r in rows]
        self.assertEqual(periods, sorted(periods, reverse=True))
        self.assertEqual(await self.titles({'year': 2027}), ['연초 보고'])
        self.assertEqual(await self.titles({'week': 53}), ['연말 보고'])
        self.assertEqual(await self.titles({'year': 2026, 'week': 1}), [])

    async def test_title_search_trims_spaces_ignores_case_and_treats_regex_characters_literally(self):
        self.assertEqual(await self.titles({'title': '  alpha  '}), ['운영 점검 Alpha', '시설 [점검] Alpha'])
        self.assertEqual(await self.titles({'title': '[점검]'}), ['시설 [점검] Alpha'])
        self.assertEqual(await self.titles({'title': '.*'}), [])
        self.assertEqual(len(await self.titles({'title': '   '})), 7)

    async def test_search_scopes_and_literal_keywords(self):
        await self.set_content(3, admin_comment='Alpha [점검] 검토 완료', manual_items=[
            self.manual_item(content='Alpha [점검] 중복 일치도 보고서 한 건으로 표시'),
        ])
        self.assertEqual(await self.titles({'search': '  aLpHa  '}),
                         ['전환 계획', '운영 점검 Alpha', '시설 [점검] Alpha'])
        self.assertEqual(await self.titles({'search': 'alpha', 'search_in': 'title'}),
                         ['운영 점검 Alpha', '시설 [점검] Alpha'])
        self.assertEqual(await self.titles({'search': 'alpha', 'search_in': 'content'}), ['전환 계획'])
        self.assertEqual(await self.titles({'search': '[점검]'}), ['전환 계획', '시설 [점검] Alpha'])
        self.assertEqual(await self.titles({'search': '.*'}), [])
        self.assertEqual(len(await self.titles({'search': '   ', 'search_in': 'content'})), 7)
        self.assertEqual(await self.titles({'title': '전환', 'search': 'alpha'}), ['전환 계획'])

    async def test_content_search_covers_manual_sections_and_saved_work_and_sr_summaries(self):
        manual = self.manual_item(
            title='수기제목표식', content='상세내용표식', impact='영향범위표식', action_plan='조치계획표식',
            background='추진배경표식', options='검토방안표식', requested_decision='의사결정표식',
        )
        sections = ['ISSUE_RISK', 'DECISION_REQUIRED', 'NETWORK', 'ANNOUNCEMENT', 'ATTENDANCE']
        sr_sections = ['new_this_week', 'completed_this_week', 'pending_items', 'open_items']
        await self.set_content(3, admin_comment='관리자코멘트표식', manual_items=[manual, *[
            self.manual_item(section, content=f'구역{i}표식') for i, section in enumerate(sections)
        ]], all_items=[self.work_item(title='이번주업무표식', epic_title='이번주에픽표식')],
            upcoming_items=[self.work_item(title='다음주업무표식', epic_title='다음주에픽표식')],
            sr_summary={section: [self.sr_item(title=f'요청{i}제목표식', sr_no=f'SR-검색-{i:04}')]
                        for i, section in enumerate(sr_sections)})
        keywords = [
            '수기제목표식', '상세내용표식', '영향범위표식', '조치계획표식', '추진배경표식', '검토방안표식',
            '의사결정표식', '관리자코멘트표식', '이번주업무표식', '이번주에픽표식', '다음주업무표식', '다음주에픽표식',
            *(f'구역{i}표식' for i in range(5)),
            *(keyword for i in range(4) for keyword in (f'요청{i}제목표식', f'SR-검색-{i:04}')),
        ]
        for keyword in keywords:
            with self.subTest(keyword=keyword):
                self.assertEqual(await self.titles({'search': keyword, 'search_in': 'content'}), ['전환 계획'])
        self.assertEqual(await self.titles({'search': '전환', 'search_in': 'content'}), [])
        self.assertEqual(await self.titles({'search': '상세내용표식', 'search_in': 'title'}), [])

    async def test_content_search_excludes_metadata_and_accepts_missing_or_null_optional_content(self):
        await self.set_content(3, admin_comment=None, manual_items=[self.manual_item(content=None)],
                               sr_summary=None, department='메타데이터표식', edit_history=[{
                                   'editor_id': ObjectId(self.user.id), 'action': '메타데이터표식',
                                   'edited_at': datetime.now(timezone.utc),
                               }])
        self.assertEqual(await self.titles({'search': '메타데이터표식'}), [])
        self.assertEqual(await self.titles({'search': '전환'}), ['전환 계획'])

    async def test_content_search_and_legacy_draft_status_are_intersected_with_other_filters(self):
        for index in [0, 1, 3, 6, 7]:
            await self.set_content(index, admin_comment='필터교집합표식')
        params = {'search': '필터교집합표식', 'search_in': 'content', 'status': 'DRAFT'}
        self.assertEqual(set(await self.titles(params)), {'시설 [점검] Alpha', '전환 계획', '기존 보고'})
        self.assertEqual(set(await self.titles({**params, 'year': 2026, 'week': 46,
                                              'date_from': '2026-11-15', 'date_to': '2026-11-16'})),
                         {'시설 [점검] Alpha', '기존 보고'})
        self.assertEqual(await self.titles({**params, 'status': 'REVIEWING', 'week': 47}), ['운영 점검 Alpha'])
        self.assertEqual(await self.titles({**params, 'search': '없는내용'}), [])

    async def test_period_overlap_is_inclusive_and_accepts_one_sided_ranges(self):
        for params, expected in [
            ({'date_from': '2026-11-15', 'date_to': '2026-11-15'}, {'시설 [점검] Alpha', '기존 보고'}),
            ({'date_from': '2026-11-15', 'date_to': '2026-11-16'}, {'시설 [점검] Alpha', '기존 보고', '운영 점검 Alpha'}),
            ({'date_from': '2026-11-18', 'date_to': '2026-11-19'}, {'운영 점검 Alpha'}),
            ({'date_to': '2026-11-15'}, {'시설 [점검] Alpha', '기존 보고'}),
            ({'date_from': '2026-11-29'}, {'운영 점검 Beta', '전환 계획', '연말 보고', '연초 보고'}),
            ({'date_from': '2026-12-31', 'date_to': '2027-01-04'}, {'연말 보고', '연초 보고'}),
            ({'year': 2026, 'date_from': '2026-12-31', 'date_to': '2027-01-04'}, {'연말 보고'}),
        ]:
            with self.subTest(params=params):
                self.assertEqual(set(await self.titles(params)), expected)

    async def test_status_filter_keeps_legacy_drafts_and_combines_every_condition(self):
        self.assertIn('기존 보고', await self.titles({'status': 'DRAFT'}))
        self.assertEqual(await self.titles({'status': 'CONFIRMED'}), ['운영 점검 Beta'])
        params = {'year': 2026, 'week': 47, 'title': 'Alpha', 'status': 'REVIEWING',
                  'date_from': '2026-11-20', 'date_to': '2026-11-25'}
        self.assertEqual(await self.titles(params), ['운영 점검 Alpha'])
        self.assertEqual(await self.titles({**params, 'status': 'CONFIRMED'}), [])

    async def test_excel_contains_exactly_the_filtered_list_including_empty_results(self):
        await self.set_content(3, manual_items=[self.manual_item(content='Alpha [점검]')])
        for params in [
            {'year': 2026, 'week': 47, 'title': 'Alpha', 'status': 'REVIEWING',
             'date_from': '2026-11-20', 'date_to': '2026-11-25'},
            {'title': '[점검]'}, {'date_from': '2026-12-31', 'date_to': '2027-01-04'},
            {'status': 'DRAFT'}, {'title': '존재하지 않는 보고'}, {},
            {'search': 'Alpha'}, {'search': 'Alpha', 'search_in': 'title'},
            {'search': '[점검]', 'search_in': 'content', 'year': 2026, 'week': 49, 'status': 'DRAFT',
             'date_from': '2026-11-30', 'date_to': '2026-12-06'},
            {'search': '없는내용', 'search_in': 'content'},
        ]:
            with self.subTest(params=params):
                expected = await self.titles(params)
                response = await self.client.get('/pm/weekly-reports/export/list', params=params)
                self.assertEqual(response.status_code, 200, response.text if response.status_code != 200 else '')
                workbook = openpyxl.load_workbook(io.BytesIO(response.content), read_only=True)
                actual = [row[4] for row in workbook.active.iter_rows(min_row=2, values_only=True)]
                self.assertEqual(actual, expected)
                workbook.close()

    async def test_invalid_filters_return_422_for_list_and_export(self):
        for params in [
            {'year': 0}, {'year': 10000}, {'week': 0}, {'week': 54}, {'week': 1.5},
            {'date_from': '2026-02-30'}, {'date_to': 'not-a-date'},
            {'date_from': '2026-11-20', 'date_to': '2026-11-19'}, {'title': 'a' * 256}, {'status': 'INVALID'},
            {'search': 'a' * 256}, {'search': '내용', 'search_in': 'invalid'},
        ]:
            for path in ['', '/export/list']:
                with self.subTest(params=params, path=path):
                    response = await self.client.get('/pm/weekly-reports' + path, params=params)
                    self.assertEqual(response.status_code, 422, response.text)

    async def test_filters_do_not_bypass_pm_permissions(self):
        self.user = UserPublic(id=str(ObjectId()), email='no-pm@example.com', permissions=[])
        for path in ['', '/export/list']:
            response = await self.client.get('/pm/weekly-reports' + path,
                                             params={'search': '보고', 'search_in': 'content'})
            self.assertEqual(response.status_code, 403, response.text)
