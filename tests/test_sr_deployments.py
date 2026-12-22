"""Deployment API integration tests. Run against a disposable MongoDB only."""
import asyncio
import os
import unittest
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch
from uuid import uuid4
from zipfile import ZipFile

from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.db.mongo import MongoClientManager as M
from app.db.sr_indexes import create_sr_indexes
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.routers.sr import deployments as api
from app.services.sr import deployment_documents as forms
from app.services.sr.deployment_documents import PURPOSE
from app.services.sr import deployments as d, deployment_results as results

KEY = '2026-12-2'
DEST = '2027-01-1'


class DeploymentPeriodTests(unittest.TestCase):
    def test_duration_in_hours_and_minutes(self):
        start = '2026-12-17T19:00'
        for end, expected in [('19:59', '59분'), ('20:00', '1시간'), ('20:01', '1시간 1분'),
                              ('20:30', '1시간 30분'), ('21:00', '2시간'), ('21:30', '2시간 30분')]:
            with self.subTest(end=end):
                self.assertEqual(forms.period(start, '2026-12-17T' + end),
                                 f'2026. 12. 17.(목) 19:00 – {end} (약 {expected} 소요)')
        self.assertTrue(forms.period('2026-12-17T23:40', '2026-12-18T02:10').endswith('(약 2시간 30분 소요)'))
        self.assertEqual(forms.period(start, '2026-12-17T21:30', short=True), '19:00 – 21:30')
        self.assertNotIn('소요', forms.period(start, ''))


class ServiceCategoryTests(unittest.TestCase):
    def test_plan_summary_prefix_matches_in_list_and_detail_without_changing_source(self):
        for text, prefix in [('(개선) **조회**', '- '), ('- 직접 입력', ''), ('* 목록', ''),
                             ('1. 번호', ''), ('  2) 번호', ''), ('', '')]:
            with self.subTest(text=text):
                member = {'item': {'sr_id': 'a'}, 'summary': text, 'detail': ''}
                row = {'members': [member]}
                listing = forms.plan_content(row)
                detail = forms.plan_content(row, detail=True)
                self.assertEqual(detail.parts[0], listing.parts[0])
                self.assertEqual(detail.parts[0]['prefix'], '- ')
                self.assertEqual(detail.text, listing.text)
                self.assertEqual(detail.text, prefix + text)
                self.assertEqual(detail.markdown, listing.markdown)
                self.assertEqual(detail.markdown, [{'text': text, 'prefix': prefix}] if text else [])
                self.assertEqual(member['summary'], text)

    def test_plan_detail_prefix_is_display_only_and_skips_existing_lists_and_images(self):
        for text, prefix in [('**세부 작업**\n확인', '· '), ('· 직접 입력', ''), ('·공백 없음', ''),
                             ('- 점검 목록', ''), ('1. 확인', ''), ('![](/api/uploads/pm/a.png)', ''), ('', '')]:
            with self.subTest(text=text):
                member = {'item': {'sr_id': 'a'}, 'summary': '설명', 'detail': text}
                block = forms.plan_content({'members': [member]}, detail=True)
                self.assertEqual(block.text, '- 설명' + ('\n' + prefix + text if text else ''))
                self.assertEqual(block.parts[-1]['prefix'], '· ')
                self.assertEqual(member['detail'], text)
                if text:
                    self.assertEqual(block.markdown[-1]['text'], text)
                    self.assertEqual(block.markdown[-1].get('prefix', ''), prefix)

    def test_every_target_in_the_appendix_uses_its_detail_category(self):
        table = next(p for p in forms.priority_page() if '대상 서비스' in p.get('rows', [[]])[0])
        category = ''
        for _, label, targets, _ in table['rows'][1:]:
            category = label or category
            for name in targets.split(', '):
                with self.subTest(name=name):
                    self.assertEqual(forms.service_category(name), category)

    def test_service_names_and_specific_functions(self):
        for name, expected in [
            ('NCDC-국가암데이터센터 포털 웹서버', '대국민 포털'),
            ('NCDC 포털 내 결재', '유료 서비스'), ('NCDC포털 데이터 제공', '유료 서비스'),
            ('결합전문기관 시스템', '유료 서비스'), ('결합전문기관 서비스', '대국민 포털'),
            ('Connect 메타 포털', '대국민 포털'), ('K CORE', '대국민 포털'),
            ('Connect WEB', '대국민 포털'), ('NCDC-국가암데이터센터 포털 내 데이터 제공', '유료 서비스'),
            ('eCRF 솔루션', '특정 사용자 포털'), ('Open API', '외부 연계 서비스'),
            ('암임상 데이터 통합 시스템', '내부 포털'), ('환류 정보 시스템', '내부 포털'),
            ('분석환경 내부 패키지 서버', '분석환경 관리'), ('분석환경', '유료 서비스'),
            ('tableau 서버', '내부 서비스'), ('Schedule Manager', '관리용 서비스'),
            ('', ''), ('테스트 포털', ''), ('미등록 시스템', ''), ('Connection Pool', ''),
        ]:
            with self.subTest(name=name):
                self.assertEqual(forms.service_category(name), expected)


@unittest.skipUnless(os.environ.get('SR_DEPLOYMENT_TEST_MONGO') == '1', 'Disposable MongoDB only')
class DeploymentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        M._client = None
        self.addCleanup(lambda: M.get_client().close())
        client = M.get_client()
        db = client['test_sr_deployment_' + uuid4().hex]
        self.enterContext(patch.object(M, 'get_db', return_value=db))

        async def drop_test_database():
            # Motor returns a Future. Wait for it before the client cleanup runs.
            await client.drop_database(db.name)

        self.addAsyncCleanup(drop_test_database)
        self.user = UserPublic(id=str(ObjectId()), email='op@example.com',
                               permissions=['sr', 'sr_manager', 'job'])
        self.notify = self.enterContext(patch('app.routers.sr.admin_requests.notify_sr_status', new_callable=AsyncMock))
        self.pm = self.enterContext(patch('app.services.sr.sr_issue_bridge.complete_linked_issues',
                                          new_callable=AsyncMock))
        await create_sr_indexes()
        await M.get_users_collection().insert_one({'_id': ObjectId(self.user.id), 'email': self.user.email,
                                                   'permissions': self.user.permissions})
        self.app = app = FastAPI()
        app.include_router(api.router, prefix='/deployments')
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.http = AsyncClient(transport=ASGITransport(app=app), base_url='http://local/deployments')
        self.addAsyncCleanup(self.http.aclose)
        self.ids = []
        for n in range(4):
            sid = ObjectId()
            self.ids.append(str(sid))
            await d.requests().insert_one({'_id': sid, 'sr_no': f'SR-{n}', 'title': f'작업 {n}',
                'status': 'IN_PROGRESS', 'requester_id': ObjectId(), 'assignee_id': ObjectId(self.user.id),
                'deployment_required': True, 'deployed': False, 'deleted_at': None})
        await self.http.post('/months/2026-12')
        await self.http.post('/months/2027-01')

    async def send(self, path, code=200, key=KEY, **payload):
        payload.setdefault('version', (await d.get(key))['version'])
        method = 'PUT' if path in ('schedule', 'links') or path.count('/') == 1 else 'POST'
        res = await self.http.request(method, f'/{key}/{path}', json=payload)
        self.assertEqual(res.status_code, code, res.text)
        return res.json()

    async def setup_round(self):
        await self.send('schedule', lead_id=self.user.id, start='2026-12-17T19:00', end='2026-12-17T20:30')
        await self.send('items', ids=self.ids)
        for i, sid in enumerate(self.ids):
            await self.send(f'items/{sid}', action='order', position=i+1, document_note='해당 없음')
        await self.send('reports', kind='PLAN', action='draft')

    async def seed_legacy_results(self, values):
        # Existing rounds could have saved per-SR results before the first report draft.
        doc = await d.get(KEY)
        doc.update(phase='REVIEW', baseline=1)
        for result in values:
            row = d.item(doc, result.pop('sr_id'))
            row['result'] = dict(result, at=d.moment(result.get('at')))
        await d.save(doc, self.user, '실적 임시 저장')

    async def review(self):
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.seed_legacy_results([
            dict(sr_id=s, outcome='SUCCESS', note='확인', at=f'2026-12-23T19:{14+i:02d}')
            for i, s in enumerate(self.ids[:2])] + [
            dict(sr_id=self.ids[2], outcome='ROLLBACK', note='지연', recovery='정상', at='2026-12-23T19:40',
                 owner='담당자', due='2026-12-28', followup='원인 분석')])

    async def test_fixed_thursdays_and_time_only_draft(self):
        for month, dates in [('2026-12', ['03', '17']), ('2027-01', ['07', '21']),
                             ('2026-10', ['01', '15']), ('2024-02', ['01', '15'])]:
            rows = (await self.http.post('/months/' + month)).json()
            self.assertEqual([r['deployment_date'] for r in reversed(rows)], [month + '-' + n for n in dates])
            self.assertTrue(all(not r['start'] for r in rows))
        await self.send('reports', kind='PLAN', action='draft', notes={'writer': '담당자'})
        self.assertIn('2026. 12. 17.(목) 시간 미정', (await self.http.get(f'/{KEY}/reports/PLAN/1/md')).text)
        await self.send('schedule', 422, start='2026-12-03T18:00', end='2026-12-03T19:00')
        await self.send('schedule', 422, start='2026-12-17T23:30', end='2026-12-17T00:30')
        await self.send('schedule', 422, start='2026-12-17T19:30', end='')
        await self.send('schedule', 422, start='2026-12-17T23:30', end='2026-12-19T00:30')
        await self.send('schedule', start='2026-12-17T23:30', end='2026-12-18T00:30')
        plan = (await self.http.get('/' + KEY)).json()['reports'][0]
        self.assertFalse(plan['stale'])
        self.assertEqual(plan['notes']['writer'], '담당자')
        self.assertIn('23:30 – 12. 18. 00:30', str(plan['pages']))

    async def test_sr_schedule_omits_results_but_keeps_report_links(self):
        sid = self.ids[0]
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.seed_legacy_results([
            dict(sr_id=sid, outcome='SUCCESS', at='2026-12-18T09:09', note='반영 확인')
        ])
        await self.send('reports', kind='RESULT', action='draft')
        link, = (await self.http.get('/sr/' + sid)).json()
        self.assertNotIn('result', link)
        self.assertEqual(link['id'], KEY)
        self.assertTrue(link['scheduled'].startswith('2026-12-17T19:00'))
        self.assertEqual([r['kind'] for r in link['reports']], ['PLAN', 'RESULT'])

        detail = (await self.http.get('/' + KEY)).json()
        result = next(row['result'] for row in detail['items'] if row['sr_id'] == sid)
        self.assertEqual(result['outcome'], 'SUCCESS')
        self.assertEqual(result['at'], d.moment('2026-12-18T09:09'))
        self.assertEqual(result['note'], '반영 확인')

    async def test_individual_schedule_uses_round_date_and_allows_overnight_end(self):
        sid = self.ids[0]
        await self.send('items', ids=[sid])
        self.assertEqual((await self.http.get('/sr/' + sid)).json()[0]['scheduled'], '2026-12-17')
        await self.send('items/' + sid, 422, action='order', scheduled='2026-12-03T17:10')
        await self.send('items/' + sid, 422, action='order', scheduled='2026-12-18T00:10')
        await self.send('schedule', start='2026-12-17T23:40', end='2026-12-18T00:30')
        await self.send('items/' + sid, action='order', scheduled='2026-12-18T00:10')
        self.assertEqual((await d.get(KEY))['items'][0]['scheduled'], '2026-12-18T00:10:00+09:00')

    async def test_old_date_only_adjusts_drafts_and_keeps_the_signed_plan(self):
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        old = {'start': '2026-12-23T19:00:00+09:00', 'end': '2026-12-23T20:30:00+09:00'}
        await d.rounds().update_one({'_id': KEY}, {'$set': {
            **old, **{f'reports.{i}.snapshot.{k}': v for i in (0, 1) for k, v in old.items()}}})
        original = await d.get(KEY)
        plan, result = (await self.http.get('/' + KEY)).json()['reports']
        self.assertIn('12. 23.(수)', str(plan['pages']))
        self.assertIn('12. 17.(목)', str(result['pages']))
        self.assertFalse(result['stale'])
        self.assertEqual(original, await d.get(KEY))
        await self.send('schedule', actual_start='2026-12-17T17:15', actual_end='2026-12-17T17:58')
        self.assertEqual(original['reports'][0], (await d.get(KEY))['reports'][0])

    async def test_actual_window_in_review_is_independent_and_exported(self):
        await self.review()
        await self.send('reports', kind='RESULT', action='draft', notes={'writer': '기존 작성자'})
        initial = await d.get(KEY)
        actual = dict(actual_start='2026-12-17T19:07', actual_end='2026-12-17T21:13')
        await self.send('schedule', 409, start='2026-12-17T18:00', end='2026-12-17T18:30')
        await self.send('schedule', 422, actual_start='2026-12-17T21:00', actual_end='')
        await self.send('schedule', 422, actual_start='2026-12-18T18:30', actual_end='2026-12-18T19:00')
        await self.send('schedule', **actual)
        await self.send('schedule', 409, version=initial['version'], **actual)
        doc = await d.get(KEY)
        self.assertEqual(doc['items'], initial['items'])
        self.assertEqual(doc['reports'][0], initial['reports'][0])
        self.assertEqual(doc['history'][-1]['action'], '실제 배포 일정 변경')
        detail = (await self.http.get('/' + KEY)).json()
        self.assertTrue(detail['actual_start'].startswith(actual['actual_start']))
        self.assertFalse(detail['reports'][-1]['stale'])
        self.assertEqual(detail['reports'][-1]['notes']['writer'], '기존 작성자')
        for kind, window in [('PLAN', '19:00 – 20:30 (약 1시간 30분 소요)'),
                             ('RESULT', '19:07 – 21:13 (약 2시간 6분 소요)')]:
            report = next(r for r in detail['reports'] if r['kind'] == kind)
            self.assertIn(window, str(report['pages']))
            url = f'/{KEY}/reports/{kind}/1'
            self.assertIn(window, (await self.http.get(url + '/md')).text)
            with ZipFile(BytesIO((await self.http.get(url + '/hwpx')).content)) as archive:
                self.assertIn(window, archive.read('Contents/section0.xml').decode())
        await self.send('schedule', actual_start='', actual_end='')
        self.assertIn('19:00 – 20:30', (await self.http.get(f'/{KEY}/reports/RESULT/1/md')).text)

    async def test_actual_window_permissions_and_revision(self):
        await self.setup_round()
        actual = dict(actual_start='2026-12-17T23:40', actual_end='2026-12-18T00:20')
        await self.send('schedule', 409, **actual)
        await self.send('reports', kind='PLAN', action='confirm')
        manager = self.user
        self.user = UserPublic(id=str(ObjectId()), email='other@example.com', permissions=['sr', 'sr_operator'])
        await self.send('schedule', 403, **actual)
        self.user = manager
        await self.send('schedule', **actual)
        self.assertTrue((await self.http.get('/' + KEY)).json()['can_record_results'])
        await self.send('reports', kind='RESULT', action='draft')
        for sid in self.ids:
            await self.send('items/' + sid, action='remove')
        await self.send('reports', kind='RESULT', action='refresh')
        await self.send('reports', kind='RESULT', action='confirm')
        frozen = (await d.get(KEY))['reports'][-1]
        self.assertIn('23:40 – 12. 18. 00:20', (await self.http.get(f'/{KEY}/reports/RESULT/1/md')).text)
        await self.send('schedule', 409, actual_start='', actual_end='')
        await self.send('reports', kind='RESULT', action='draft', reason='실제 시간 정정')
        await self.send('schedule', actual_start='2026-12-17T19:03', actual_end='2026-12-17T19:40')
        await self.send('reports', kind='RESULT', action='confirm')
        self.assertEqual((await d.get(KEY))['reports'][1], frozen)
        self.assertIn('19:03 – 19:40', (await self.http.get(f'/{KEY}/reports/RESULT/2/md')).text)

    async def test_history_distinguishes_target_order_schedule_and_missing_plan_reason(self):
        await self.send('items', ids=self.ids[:2])
        target = 'items/' + self.ids[0]
        before = await d.get(KEY)
        await self.send(target, action='order', position=1)
        self.assertEqual((await d.get(KEY))['history'], before['history'])
        await self.send(target, action='order', position=2, scheduled='2026-12-17T17:30',
                        document_note='작업계획서 추후 연결')
        event = (await d.get(KEY))['history'][-1]
        self.assertEqual(event['detail'], 'SR-0 · 순서 1번 → 2번 · 예정 회차 일정 → 2026-12-17T17:30:00+09:00'
                                         ' · 작업계획서 미연결 사유 입력')
        await self.send(target, action='order', position=2, scheduled='2026-12-17T17:30',
                        document_note='해당 없음')
        self.assertEqual((await d.get(KEY))['history'][-1]['detail'], 'SR-0 · 작업계획서 미연결 사유 수정')
        await self.send(target, action='order', position=2)
        event = (await d.get(KEY))['history'][-1]
        self.assertIn('→ 회차 일정 · 작업계획서 미연결 사유 삭제', event['detail'])

    async def test_history_records_changed_fields_without_report_content(self):
        await M.get_users_collection().update_one({'_id': ObjectId(self.user.id)},
                                                  {'$set': {'full_name': '작업자'}})
        for sid in self.ids[:2]:
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {'related_system': '포털'}})
        await self.setup_round()
        doc = await d.get(KEY)
        target = [h for h in doc['history'] if h['action'] == '대상 변경'][0]
        self.assertEqual(target['detail'], 'SR-0 · 작업계획서 미연결 사유 입력')
        plan = doc['reports'][0]
        scope, _ = next(forms.plan_groups(plan['snapshot']['items'], plan['notes']))
        notes = {'summary' + self.ids[0]: '본문은 남기지 않음', 'date': plan['notes']['date'],
                 'detail' + self.ids[0]: '![](/api/uploads/pm/private.png)'}
        await self.send('reports', kind='PLAN', action='save', notes=notes,
                        worker_ids={'workers' + scope: [self.user.id]})
        history = (await self.http.get('/' + KEY)).json()['history']
        self.assertCountEqual(history[-1]['changes'], ['SR-0 · 설명, 세부사항', 'SR-0, SR-1 · 작업자'])
        self.assertNotIn('본문은 남기지 않음', str(history))
        self.assertNotIn('private.png', str(history))
        await self.send('schedule', start='2026-12-17T19:30', end='2026-12-17T21:00')
        self.assertEqual((await d.get(KEY))['history'][-1]['action'], '계획 배포 일정 변경')
        # Draft times already reflect the schedule edit. Refresh only captures unrelated changes.
        await d.requests().update_one({'_id': ObjectId(self.ids[1])}, {'$set': {'title': '제목 수정'}})
        await self.send('reports', kind='PLAN', action='refresh', notes=notes)
        self.assertEqual((await d.get(KEY))['history'][-1]['changes'], ['SR-1 정보 변경'])
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('reports', kind='RESULT', action='save',
                        notes={'before' + self.ids[1]: '전', 'check' + scope: '확인함'})
        self.assertCountEqual((await d.get(KEY))['history'][-1]['changes'],
                              ['SR-1 · 작업 전', 'SR-0, SR-1 · 확인 결과'])

    async def test_target_requester_is_distinct_from_assignee_and_stays_out_of_reports(self):
        first = ObjectId(self.ids[0])
        await d.requests().update_one({'_id': first}, {'$set': {'requester_name': '김요청', 'assignee_name': '박담당'}})
        await self.setup_round()
        detail = (await self.http.get('/' + KEY)).json()
        row = detail['items'][0]
        self.assertEqual((row['requester_name'], row['assignee']), ('김요청', '박담당'))
        self.assertEqual(detail['items'][1]['requester_name'], '')
        await d.requests().update_one({'_id': first}, {'$set': {'requester_name': '최요청'}})
        detail = (await self.http.get('/' + KEY)).json()
        self.assertEqual(detail['items'][0]['requester_name'], '최요청')
        self.assertFalse(detail['reports'][0]['stale'])
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('reports', kind='RESULT', action='confirm')
        # Old closed rounds did not store a requester. A read must not rewrite them.
        await d.rounds().update_one({'_id': KEY}, {'$unset': {'items.0.requester_name': ''}})
        original = await d.get(KEY)
        detail = (await self.http.get('/' + KEY)).json()
        self.assertEqual(detail['items'][0]['requester_name'], '최요청')
        self.assertNotIn('최요청', str(detail['reports']))
        self.assertEqual(await d.get(KEY), original)

    async def test_target_status_tracks_original_sr_even_after_result_confirmation(self):
        from app.routers.sr import admin_requests
        self.app.include_router(admin_requests.router, prefix='/admin')
        sid = self.ids[0]
        await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {
            'request_type': 'IMPROVEMENT', 'requester_name': '요청자', 'requester_department': '기획팀',
            'requester_email': 'user@example.org', 'priority': 'MEDIUM', 'is_urgent': False,
            'compliance_related': False, 'created_at': d.now(), 'created_by': '작성자',
            'updated_at': d.now(), 'updated_by': '작성자'}})
        url = f'http://local/admin/{sid}/status'
        await self.setup_round()
        response = await self.http.post(url, json={'status': 'ON_HOLD', 'reason': '추가 확인'})
        self.assertEqual(response.status_code, 200, response.text)
        detail = (await self.http.get('/' + KEY)).json()
        self.assertEqual(detail['items'][0]['status'], 'ON_HOLD')
        self.assertEqual(detail['items'][0]['blocked'], '보류')
        self.assertIn('ON_HOLD', detail['status_targets'])
        history = await M.get_db()[M.SR_STATUS_HISTORIES].find_one({'sr_id': sid})
        self.assertEqual(history['reason'], '추가 확인')
        self.assertEqual((await self.http.post(url, json={'status': 'REVIEWING'})).status_code, 200)
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        self.assertEqual((await self.http.post(url, json={'status': 'COMPLETED'})).status_code, 400)
        response = await self.http.post(url, json={'status': 'COMPLETED', 'process_result': '검증 완료'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((await self.http.get('/' + KEY)).json()['completion_count'], 3)
        await self.send('reports', kind='RESULT', action='refresh')
        await self.send('reports', kind='RESULT', action='confirm')
        original = await d.get(KEY)
        self.assertEqual((await self.http.post(url, json={'status': 'CLOSED'})).status_code, 200)
        detail = (await self.http.get('/' + KEY)).json()
        self.assertEqual(detail['items'][0]['status'], 'CLOSED')
        self.assertEqual(detail['reports'][-1]['snapshot']['items'][0]['status'], 'COMPLETED')
        self.assertEqual(await d.get(KEY), original)

    async def test_target_status_options_and_unavailable_sr(self):
        await self.setup_round()
        self.user.permissions = ['sr', 'sr_operator']
        await d.requests().update_one({'_id': ObjectId(self.ids[0])}, {'$set': {'deleted_at': d.now()}})
        detail = (await self.http.get('/' + KEY)).json()
        self.assertIn('IN_PROGRESS', detail['status_targets'])
        self.assertNotIn('REJECTED', detail['status_targets'])
        self.assertTrue(detail['items'][0]['status_read_only'])
        self.assertFalse(detail['items'][1]['status_read_only'])

    async def test_confirm_result_completes_all_targets_without_manual_entries(self):
        for sid, status in zip(self.ids, ('SUBMITTED', 'APPROVED', 'ASSIGNED', 'IN_PROGRESS')):
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {
                'status': status, 'assignee_id': ObjectId(), 'deployment_required': False}})
        await d.requests().update_one({'_id': ObjectId(self.ids[0])}, {'$set': {'process_result': '기존 안내'}})
        await self.setup_round()
        originals = await d.sources(self.ids)
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('schedule', actual_start='2026-12-17T19:07', actual_end='2026-12-17T21:13')
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('reports', kind='RESULT', action='save', notes={'after' + self.ids[0]: '조회 확인'})
        self.assertEqual(await d.sources(self.ids), originals)
        self.notify.assert_not_awaited()
        await self.send('reports', kind='RESULT', action='confirm')
        doc = await d.get(KEY)
        self.assertEqual(doc['phase'], 'CLOSED')
        self.assertNotIn('active', doc)
        records = await d.sources(self.ids)
        self.assertEqual([records[s]['status'] for s in self.ids], ['COMPLETED'] * 4)
        self.assertTrue(all(r['completed'] and r['applied'] for r in doc['items']))
        for sid in self.ids:
            sr = await d.requests().find_one({'_id': ObjectId(sid)})
            self.assertTrue(sr['deployed'])
            self.assertEqual(d.kst(sr['deployed_at']), '2026-12-17T21:13:00+09:00')
            self.assertEqual(d.kst(sr['actual_completed_at']), doc['reports'][-1]['confirmed'])
            self.assertTrue(sr['process_result'])
            if sid == self.ids[0]:
                self.assertEqual(sr['process_result'], '기존 안내')
            history = await M.get_db()[M.SR_STATUS_HISTORIES].find_one({'sr_id': sid})
            self.assertEqual(history['previous_status'], originals[sid]['status'])
            self.assertEqual(history['new_status'], 'COMPLETED')
            self.assertEqual(history['process_result'], sr['process_result'])
        self.assertEqual(self.notify.await_count, 4)
        self.pm.assert_not_awaited()
        report = (await self.http.get('/' + KEY)).json()['reports'][-1]
        url = f'/{KEY}/reports/RESULT/1'
        with ZipFile(BytesIO((await self.http.get(url + '/hwpx')).content)) as archive:
            xml = archive.read('Contents/section0.xml').decode()
        for content in (str(report['pages']), xml, (await self.http.get(url + '/md')).text):
            self.assertIn('조회 확인', content)
            for hidden in ('미입력', '※ 성공', 'SR 처리 완료', '기존 안내'):
                self.assertNotIn(hidden, content)
        await self.send('items', key=DEST, ids=self.ids)

    async def test_result_confirmation_excludes_terminal_and_unlinked_targets(self):
        for sid, status in zip(self.ids, ['COMPLETED', 'CONFIRMING', 'CLOSED', 'IN_PROGRESS']):
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {'status': status}})
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('items/' + self.ids[-1], action='remove', reason='다음 주 점검')
        await self.send('reports', kind='RESULT', action='refresh')
        before = await d.sources(self.ids)
        await self.send('reports', kind='RESULT', action='confirm')
        self.assertEqual(await d.sources(self.ids), before)
        self.notify.assert_not_awaited()
        self.pm.assert_not_awaited()

    async def test_first_result_requires_current_plan_and_authorized_target(self):
        await self.setup_round()
        sid = self.ids[0]
        values = [dict(sr_id=sid, outcome='SUCCESS', at='2026-12-23T21:00', note='확인')]
        self.assertFalse((await self.http.get('/' + KEY)).json()['can_record_results'])
        response = await self.http.put(f'/{KEY}/results', json={'version': 1, 'values': values})
        self.assertIn(response.status_code, (404, 405))
        await self.send('reports', 422, kind='RESULT', action='draft')
        await self.send('reports', kind='PLAN', action='confirm')
        self.assertTrue((await self.http.get('/' + KEY)).json()['can_record_results'])
        for action in ('start', 'end'):
            await self.send('phase', 422, action=action, at='2026-12-23T19:03')
        response = await self.http.post(f'/{KEY}/items/{sid}/apply', json={'version': 1, 'deploy': True})
        self.assertIn(response.status_code, (404, 405))
        doc = await d.get(KEY)
        self.assertEqual((doc['phase'], doc['baseline']), ('PLANNED', 0))
        await self.send('reports', kind='RESULT', action='draft')
        operator = self.user
        self.user = UserPublic(id=str(ObjectId()), email='other@example.com', permissions=['sr', 'sr_operator'])
        await self.send('reports', 403, kind='RESULT', action='confirm')
        self.user = operator
        doc = await d.get(KEY)
        self.assertEqual((doc['phase'], doc['baseline']), ('REVIEW', 1))
        self.assertFalse(doc.get('started') or doc.get('ended'))
        self.assertFalse((await d.sources([sid]))[sid]['deployed'])
        before = d.kst(d.now())
        await self.send('reports', kind='RESULT', action='confirm')
        current = (await d.sources([sid]))[sid]
        self.assertTrue(current['deployed'])
        self.assertTrue(before <= d.kst(current['deployed_at']) <= d.kst(d.now()))
        self.assertEqual(self.notify.await_count, len(self.ids))

    async def test_legacy_running_round_needs_no_end_and_preserves_prior_times(self):
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await d.rounds().update_one({'_id': KEY}, {'$set': {
            'phase': 'RUNNING', 'baseline': 1, 'started': '2026-12-23T19:03', 'ended': ''}})
        self.assertEqual((await self.http.get('/' + KEY)).json()['phase'], 'REVIEW')
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('reports', kind='RESULT', action='confirm')
        self.assertEqual((await d.get(KEY))['phase'], 'CLOSED')
        await d.rounds().update_one({'_id': KEY}, {'$set': {
            'reports.1.snapshot.started': '2026-12-23T19:03',
            'reports.1.snapshot.ended': '2026-12-23T20:12'}})
        md = (await self.http.get(f'/{KEY}/reports/RESULT/1/md')).text
        self.assertIn('(약 1시간 9분 소요)', md)
        self.assertIn('### (일시)', md)
        self.assertNotIn('계획 일시', md)

    async def test_full_flow(self):
        await self.review()
        a, b, c, e = self.ids
        await self.send(f'items/{e}/move', target=DEST, reason='검증 연기')
        await self.send(f'items/{e}/move', target=DEST, reason='검증 연기')
        self.assertEqual(len((await d.get(DEST))['items']), 1)
        await self.send('reports', kind='RESULT', action='draft')
        self.assertEqual((await self.http.get('/'+KEY)).json()['completion_count'], 2)
        await self.send('reports', kind='RESULT', action='confirm')
        records = await d.sources(self.ids)
        self.assertEqual([records[s]['deployed'] for s in self.ids], [True, True, False, False])
        self.assertEqual([records[s]['status'] for s in self.ids], ['COMPLETED']*2 + ['IN_PROGRESS']*2)
        self.assertEqual(records[a]['deployed_at'].hour, 10)
        self.assertEqual(self.notify.await_count, 2)
        await d.requests().update_one({'_id': ObjectId(a)}, {'$set': {'status': 'IN_PROGRESS'}})
        await self.send('reports', kind='RESULT', action='draft', reason='후속 조치 수정')
        await self.send('reports', kind='RESULT', action='confirm', notes={'check'+a: '최종 확인'})
        r = (await self.http.get('/'+KEY)).json()
        self.assertEqual(r['phase'], 'CLOSED')
        self.assertEqual(len(r['reports']), 3)
        self.assertEqual(r['reports'][2]['snapshot']['baseline'], 1)
        self.assertEqual(r['reports'][2]['notes']['check'+a], '최종 확인')
        self.assertEqual(len(r['reports'][1]['snapshot']['items']), 4)
        self.assertEqual(self.notify.await_count, 2)
        self.assertEqual((await d.sources([a]))[a]['status'], 'IN_PROGRESS')
        self.assertEqual(await M.get_db()[M.SR_STATUS_HISTORIES].count_documents({}), 2)

    async def test_parallel_and_conflict(self):
        await self.http.post('/months/2026-12')
        self.assertEqual(len((await self.http.get('http://local/deployments?month=2026-12')).json()), 2)
        responses = await asyncio.gather(*(self.http.post(f'/{k}/items', json={'version':1,'ids':self.ids})
                                           for k in (KEY, DEST)))
        self.assertEqual(sorted(r.status_code for r in responses), [200,409])
        winner = KEY if responses[0].status_code == 200 else DEST
        self.assertEqual((await self.http.get('/candidates')).json(), {'items': [], 'more': False})
        await self.send('items', 409, key=winner, ids=self.ids, version=1)
        await self.send('phase', key=winner, action='cancel', reason='취소')
        released = (await self.http.get('/candidates')).json()['items']
        self.assertCountEqual([r['sr_id'] for r in released], self.ids)
        self.assertTrue(all(not r['blocked'] for r in released))

    async def test_plan_uses_fixed_lead_without_a_delegate(self):
        await self.send('schedule', start='2026-12-17T19:00', end='2026-12-17T20:30')
        sid = self.ids[0]
        await self.send('items', ids=[sid])
        await self.send(f'items/{sid}', action='order', position=1, document_note='해당 없음')
        await self.send('reports', kind='PLAN', action='draft')
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        doc = await d.get(KEY)
        self.assertEqual(doc['phase'], 'REVIEW')
        self.assertEqual(doc['baseline'], 1)
        self.assertFalse(doc.get('started') or doc.get('ended'))
        self.assertFalse(doc['reports'][-1]['snapshot'].get('started'))
        await self.send('reports', kind='RESULT', action='confirm')
        self.assertEqual(doc['reports'][0]['snapshot']['lead_name'], '차효성(데이터운영팀장)')
        self.assertEqual(doc['lead_id'], '')

    async def test_plan_lead_is_independent_of_delegation_and_preserves_signed_editions(self):
        await self.setup_round()
        fixed = '차효성(데이터운영팀장)'
        legacy = {'$set': {'reports.0.snapshot.lead_name': '기존 담당자',
                           'reports.0.snapshot.lead_id': self.user.id}}

        async def plans():
            detail = (await self.http.get('/' + KEY)).json()
            self.assertEqual(detail['plan_lead'], fixed)
            self.assertFalse(detail['reports'][-1]['stale'])
            return [next(b for b in r['pages'][0] if b.get('style') == 'roles')['rows'][1][2]
                    for r in detail['reports']]

        await d.rounds().update_one({'_id': KEY}, legacy)
        self.assertEqual(await plans(), [fixed])
        await self.send('reports', kind='PLAN', action='confirm', notes={'lead_name': '이름 변경 시도'})
        await self.send('schedule', lead_id='', start='2026-12-17T19:00', end='2026-12-17T20:30')
        self.assertEqual(await plans(), [fixed])
        await d.rounds().update_one({'_id': KEY}, legacy)
        self.assertEqual(await plans(), ['기존 담당자'])
        await self.send('reports', kind='PLAN', action='draft', reason='대상 변경')
        self.assertEqual(await plans(), ['기존 담당자', fixed])

    async def test_lead_preserved_until_manager_clears_it(self):
        times = dict(start='2026-12-17T19:00', end='2026-12-17T20:30')
        await self.send('schedule', lead_id=self.user.id, **times)
        await self.send('schedule', start=times['start'], end='2026-12-17T21:00')
        self.assertEqual((await d.get(KEY))['lead_id'], self.user.id)
        self.user.permissions = ['sr', 'sr_operator']
        await self.send('schedule', 403, lead_id='', **times)
        self.user.permissions = ['sr', 'sr_manager']
        await self.send('schedule', lead_id='', **times)
        doc = await d.get(KEY)
        self.assertEqual((doc['lead_id'], doc['lead_name']), ('', ''))

    async def test_plan_revision_and_stale(self):
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('schedule', lead_id=self.user.id, start='2026-12-17T23:00', end='2026-12-18T01:00')
        self.assertFalse((await self.http.get('/' + KEY)).json()['can_record_results'])
        await self.send('reports', 409, kind='RESULT', action='draft')
        await self.send('reports', kind='PLAN', action='draft', reason='연기')
        self.assertFalse((await self.http.get('/' + KEY)).json()['can_record_results'])
        await self.send('reports', 422, kind='RESULT', action='draft')
        self.assertEqual((await d.get(KEY))['baseline'], 0)
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        self.assertEqual((await d.get(KEY))['baseline'], 2)
        await self.send('phase', 422, action='cancel', reason='취소')

    async def test_retry_only_pending_sr_after_interrupted_confirm(self):
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        original = results.complete_one

        async def interrupted(doc, row, token, actor):
            if row['sr_id'] == self.ids[1]:
                raise RuntimeError('Temporary database error')
            return await original(doc, row, token, actor)

        with patch.object(results, 'complete_one', interrupted), self.assertLogs(results.logger, 'ERROR'):
            await self.send('reports', kind='RESULT', action='confirm')
        doc = await d.get(KEY)
        self.assertEqual(doc['phase'], 'CLOSED')
        self.assertEqual(doc['active'], [self.ids[1]])
        detail = (await self.http.get('/'+KEY)).json()
        self.assertEqual(detail['completion_pending'], 1)
        self.assertNotIn('completion', detail)
        self.assertEqual(self.notify.await_count, 3)
        await self.send('reports', 409, kind='RESULT', action='draft', reason='확정 후 수정')
        await results.finish(doc)
        self.assertEqual(self.notify.await_count, 4)
        self.assertNotIn('completion', await d.get(KEY))
        self.assertEqual(await M.get_db()[M.SR_STATUS_HISTORIES].count_documents({}), 4)

    async def test_automatic_retry_after_interruption_preserves_history_and_notifications(self):
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        save = d.save

        async def interrupt(doc, *args, **kwargs):
            if kwargs.get('finishing'):
                raise RuntimeError('Simulated loss of final acknowledgement')
            await save(doc, *args, **kwargs)

        with patch.object(d, 'save', interrupt), self.assertLogs(results.logger, 'ERROR'):
            await self.send('reports', kind='RESULT', action='confirm')
        self.assertEqual(self.notify.await_count, 4)
        self.assertEqual((await d.get(KEY))['phase'], 'CLOSED')
        await d.rounds().update_one({'_id': KEY}, {'$set': {'completion.retry_after': d.now()}})
        await asyncio.gather(results.resume_due(), results.resume_due())
        self.assertNotIn('completion', await d.get(KEY))
        self.assertEqual(self.notify.await_count, 4)
        self.assertEqual(await M.get_db()[M.SR_STATUS_HISTORIES].count_documents({}), 4)

    async def test_parallel_confirm_and_replay_only_complete_once(self):
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        payload = dict(version=(await d.get(KEY))['version'], kind='RESULT', action='confirm')
        replies = await asyncio.gather(*(self.http.post(f'/{KEY}/reports', json=payload) for _ in range(2)))
        self.assertEqual(sorted(r.status_code for r in replies), [200, 409])
        await self.send('reports', 409, **payload)
        self.assertEqual(self.notify.await_count, 4)
        self.assertEqual(await M.get_db()[M.SR_STATUS_HISTORIES].count_documents({}), 4)
        self.assertEqual(len((await d.get(KEY))['reports']), 2)

    async def test_work_links_and_permissions(self):
        await self.setup_round()
        eid, tid = ObjectId(), ObjectId()
        await M.get_form_templates_collection().insert_one({'_id': tid, 'menu': 'Job',
            'template_key': 'JOB-PLAN-SERVICE', 'title': '작업계획서'})
        await M.get_form_entries_collection().insert_one({'_id': eid, 'template_id':str(tid),
            'data': {'기본': {'작업명': '테스트원본'}}, 'linked_assets':[], 'created_at': d.now()})
        await self.send('links', kind='PLAN', entry_id=str(eid), sr_ids=self.ids[:2])
        await self.send('reports', 409, kind='PLAN', action='confirm')
        await self.send('reports', kind='PLAN', action='refresh')
        await self.send('reports', kind='PLAN', action='confirm')
        await M.get_form_entries_collection().update_one({'_id':eid}, {'$set': {'is_deleted': True}})
        read = (await self.http.get('/'+KEY)).json()
        self.assertEqual(len(read['reports'][0]['snapshot']['links']),1)
        self.assertIsNone(read['links'][0]['current'])
        self.user.permissions.remove('job')
        self.assertNotIn('테스트원본', (await self.http.get('/'+KEY)).text)
        self.assertEqual((await self.http.get('/documents?kind=PLAN')).status_code,403)
        self.user.permissions = ['sr','sr_requester']
        self.assertEqual((await self.http.get('/'+KEY)).status_code,403)
        sid = self.ids[0]
        self.assertEqual((await self.http.get('/sr/'+sid)).status_code,403)
        self.user.id = str((await d.requests().find_one({'_id':ObjectId(sid)}))['requester_id'])
        self.assertEqual(list((await self.http.get('/sr/'+sid)).json()[0]), ['scheduled'])


    async def test_operator_can_add_srs_regardless_of_assignee(self):
        own, other, unassigned, remaining = self.ids
        self.user = UserPublic(id=str(ObjectId()), email='second@example.com', permissions=['sr', 'sr_operator'])
        await d.requests().update_one({'_id': ObjectId(own)}, {'$set': {'assignee_id': ObjectId(self.user.id)}})
        await d.requests().update_one({'_id': ObjectId(unassigned)}, {'$set': {
            'assignee_id': None, 'deployment_required': False}})
        before = await d.sources(self.ids)
        candidates = (await self.http.get('/candidates')).json()['items']
        self.assertCountEqual([r['sr_id'] for r in candidates], self.ids)
        selected = [own, other, unassigned]
        await self.send('items', ids=selected)
        self.assertEqual([r['sr_id'] for r in (await d.get(KEY))['items']], selected)
        self.assertEqual(await d.sources(self.ids), before)
        candidates = (await self.http.get('/candidates')).json()['items']
        self.assertEqual([r['sr_id'] for r in candidates], [remaining])
        await self.send('items', 409, key=DEST, ids=[other])
        await self.send(f'items/{other}', 403, action='remove')

    async def test_operator_scope_and_assignment_change(self):
        original = self.user
        self.user = UserPublic(id=str(ObjectId()), email='requester@example.com', permissions=['sr'])
        await self.send('items', 403, ids=self.ids[:1])
        self.user = UserPublic(id=str(ObjectId()), email='second@example.com', permissions=['sr', 'sr_operator'])
        self.assertEqual((await self.http.post('/months/2027-02')).status_code, 403)
        await self.send('schedule', 403, lead_id='', start='', end='')
        self.user = original
        await self.review()
        sid = self.ids[0]
        await self.send('reports', kind='RESULT', action='draft')
        await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {'assignee_id': ObjectId()}})
        await self.send('reports', 409, kind='RESULT', action='confirm')
        self.assertFalse((await d.sources([sid]))[sid]['deployed'])
        self.notify.assert_not_awaited()
        await self.send('reports', kind='RESULT', action='refresh')
        await self.send('reports', kind='RESULT', action='confirm')
        self.assertEqual((await d.sources([sid]))[sid]['status'], 'COMPLETED')
        self.pm.assert_not_awaited()

    async def test_candidates_use_requested_due_date_in_korea(self):
        first, second = self.ids[:2]
        other_dates = {'desired_deploy_date': datetime(2026, 12, 24),
                       'planned_due_date': datetime(2026, 12, 14)}
        await d.requests().update_one({'_id': ObjectId(first)}, {'$set': {
            **other_dates, 'desired_due_date': datetime.fromisoformat('2026-12-16T00:00+09:00')}})
        await d.requests().update_one({'_id': ObjectId(second)}, {'$set': other_dates})
        rows = (await self.http.get('/candidates?search=SR-')).json()['items']
        dates = {row['sr_id']: row['desired'] for row in rows}
        self.assertEqual(dates[first], '2026-12-16')
        self.assertEqual(dates[second], '')
        await self.send('items', ids=[first, second])
        for sid, expected in [(first, '2026-12-16'), (second, '')]:
            sr = await d.requests().find_one({'_id': ObjectId(sid)})
            self.assertEqual(d.kst(sr.get('desired_due_date'))[:10], expected)

    async def test_filters_and_review_candidates(self):
        from app.routers.sr.admin_requests import router
        self.app.include_router(router, prefix='/admin-sr')
        for sid, updates in zip(self.ids[1:], [
            {'status': 'CLOSED'}, {'deployed': True}, {'deployment_required': False}
        ]):
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': updates})
        initial = (await self.http.get('/candidates')).json()['items']
        self.assertCountEqual([r['sr_id'] for r in initial], self.ids)
        self.assertTrue(all(not r['blocked'] for r in initial))
        result = await self.http.get('/candidates?search=sr')
        self.assertEqual(initial, result.json()['items'])
        result = await self.http.get('/candidates?review=true&search=sr')
        self.assertEqual({r['sr_id'] for r in result.json()['items']}, set(self.ids[1:3]))
        self.assertTrue(all(not r['blocked'] for r in result.json()['items']))
        await self.send('items', ids=self.ids[:1])
        for key, count in [('needed', 3), ('unassigned', 3), (KEY, 1)]:
            stat = await self.http.get('http://local/admin-sr/stats/summary?deployment=' + key)
            self.assertEqual(stat.status_code, 200, stat.text)
            self.assertEqual(stat.json()['total'], count)

    async def test_only_unassigned_submitted_srs_can_be_added(self):
        a, b, c, e = self.ids
        await self.send('items', key=DEST, ids=[a])
        await d.requests().update_one({'_id': ObjectId(b)}, {'$set': {'status': 'ON_HOLD'}})
        await d.requests().update_one({'_id': ObjectId(c)}, {'$set': {'status': 'DRAFT'}})
        await d.requests().update_one({'_id': ObjectId(e)}, {'$set': {'deleted_at': d.now()}})
        response = await self.http.get('/candidates', params={'search': '  작업  '})
        rows = response.json()['items']
        self.assertEqual([r['sr_id'] for r in rows], [b])
        self.assertFalse(rows[0]['blocked'])
        self.assertEqual((await self.http.get('/candidates?search=SR-0')).json()['items'], [])
        self.assertEqual((await self.http.get('/candidates')).json()['items'], rows)
        self.assertEqual((await self.http.get('/candidates?search=%20')).json()['items'], rows)
        self.assertEqual((await self.http.get('/candidates?search=.*')).json()['items'], [])
        await self.send('items', 409, ids=[a])
        await self.send('items', 422, ids=[c])
        await self.send('items', 422, ids=[e])
        self.assertEqual((await d.get(KEY))['items'], [])
        await self.send('items', ids=[b])
        self.assertEqual((await self.http.get('/candidates')).json()['items'], [])
        await self.send(f'items/{a}', key=DEST, action='remove')
        released = (await self.http.get('/candidates?search=SR-0')).json()['items']
        self.assertEqual([r['sr_id'] for r in released], [a])

    async def test_candidates_hide_assignments_across_rounds_even_in_review(self):
        a, b, c, e = self.ids
        await self.send('items', ids=[a])
        await self.send('items', key=DEST, ids=[b])
        await d.requests().update_many({'_id': {'$in': [ObjectId(s) for s in (a, b, c)]}},
                                       {'$set': {'status': 'CLOSED'}})
        for review, expected in [(False, [c, e]), (True, [c])]:
            for search in ('', 'SR-', '작업'):
                result = await self.http.get('/candidates', params={'review': review, 'search': search})
                self.assertCountEqual([r['sr_id'] for r in result.json()['items']], expected)

    async def test_candidates_search_requester_and_assignee_names(self):
        a, b, c, assigned = self.ids
        for sid, requester, assignee in [
            (a, '김서진', None), (b, '이도윤', '김서진'),
            (c, '박하늘', 'Lee.J'), (assigned, '김서진', 'Lee.J'),
        ]:
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {
                'requester_name': requester, 'assignee_name': assignee}})
        await self.send('items', key=DEST, ids=[assigned])
        for keyword, expected in [
            ('  서진  ', [b, a]), ('도윤', [b]), ('lee.j', [c]), ('lee.*', []),
        ]:
            with self.subTest(keyword=keyword):
                result = await self.http.get('/candidates', params={'search': keyword})
                self.assertEqual([r['sr_id'] for r in result.json()['items']], expected)

    async def test_search_pages_all_submitted_srs(self):
        await d.requests().insert_many([
            {'sr_no': f'SR-2025-{n:04d}', 'title': '이전 연도 요청', 'status': 'SUBMITTED'}
            for n in range(52)])
        initial = (await self.http.get('/candidates')).json()
        more = (await self.http.get('/candidates?offset=50')).json()
        self.assertTrue(initial['more'])
        self.assertEqual(len(initial['items']), 50)
        self.assertFalse(more['more'])
        self.assertEqual(len(more['items']), 6)
        self.assertEqual(len({r['sr_id'] for r in initial['items'] + more['items']}), 56)
        first = (await self.http.get('/candidates?search=sr-2025')).json()
        second = (await self.http.get('/candidates?search=sr-2025&offset=50')).json()
        self.assertTrue(first['more'])
        self.assertEqual(len(first['items']), 50)
        self.assertFalse(second['more'])
        self.assertEqual([r['sr_no'] for r in second['items']], ['SR-2025-0001', 'SR-2025-0000'])
        self.assertTrue(all(not r['blocked'] for r in first['items'] + second['items']))

        # Removing two high-numbered SRs must leave a full page with no phantom next page.
        assigned = [row['sr_id'] for row in first['items'][:2]]
        await self.send('items', ids=assigned)
        page = (await self.http.get('/candidates?search=sr-2025')).json()
        self.assertFalse(page['more'])
        self.assertEqual(page['items'], first['items'][2:] + second['items'])

    async def test_selection_is_independent_of_sr_status_and_deployment_flags(self):
        states = ['SUBMITTED', 'CLOSED', 'REJECTED', 'CANCELLED']
        for sid, status in zip(self.ids, states):
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {
                'status': status, 'deployment_required': False, 'assignee_id': None}})
        await d.requests().update_one({'_id': ObjectId(self.ids[1])}, {'$set': {
            'deployed': True, 'deployed_at': d.now(), 'deployment_item': str(ObjectId())}})
        originals = await d.sources(self.ids)
        await self.setup_round()
        self.assertEqual(await d.sources(self.ids), originals)
        plan = (await d.get(KEY))['reports'][0]['snapshot']
        self.assertCountEqual([item['sr_id'] for item in plan['items']], self.ids)
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('schedule', actual_start='2026-12-17T19:10', actual_end='2026-12-17T19:23')
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('reports', kind='RESULT', action='confirm')
        records = await d.sources(self.ids)
        first = records[self.ids[0]]
        self.assertEqual(first['status'], 'COMPLETED')
        self.assertFalse(first['deployment_required'])
        self.assertEqual(d.kst(first['deployed_at']), '2026-12-17T19:23:00+09:00')
        for sid in self.ids[1:]:
            self.assertEqual(records[sid], originals[sid])
        self.notify.assert_awaited_once()
        self.assertEqual(len((await d.get(KEY))['reports'][-1]['snapshot']['items']), 4)

    async def test_pre_move_interruption_and_retry(self):
        await self.setup_round()
        sid = self.ids[0]
        save = d.save

        async def interrupt(doc, user, action, detail=''):
            if action == '이동 완료':
                raise ConnectionError('interrupted')
            await save(doc, user, action, detail)

        with patch.object(d, 'save', side_effect=interrupt):
            with self.assertRaises(ConnectionError):
                await self.send(f'items/{sid}/move', target=DEST, reason='변경')
        self.assertTrue(d.pending_move(await d.get(DEST)))
        waiting = (await self.http.get('/' + DEST)).json()['items']
        self.assertTrue(waiting[0]['incoming'])
        await self.send(f'items/{sid}/move', target=DEST, reason='변경')
        self.assertFalse(d.pending_move(await d.get(DEST)))
        self.assertEqual(len((await d.get(DEST))['items']), 1)
        await self.send('reports', kind='PLAN', action='refresh')
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        self.assertEqual(d.summary(await d.get(KEY))['count'], 3)
        self.assertEqual((await d.get(DEST))['active'], [sid])
        self.assertEqual(len((await self.http.get('/sr/'+sid)).json()), 2)

    async def test_legacy_outcomes_and_blocked_status_preserved(self):
        await self.review()
        first, second, third, last = self.ids
        await self.seed_legacy_results([dict(sr_id=first, outcome='FAILED', note='중단')])
        await self.send('reports', kind='RESULT', action='draft')
        await d.requests().update_one({'_id': ObjectId(last)}, {'$set': {'status': 'ON_HOLD'}})
        await self.send('reports', 409, kind='RESULT', action='confirm')
        self.notify.assert_not_awaited()
        await self.send('reports', kind='RESULT', action='refresh')
        await self.send('reports', kind='RESULT', action='confirm')
        await self.send(f'items/{third}/move', target=DEST, reason='후속 배포')
        report = (await d.get(KEY))['reports'][-1]
        self.assertEqual([i['result']['outcome'] for i in report['snapshot']['items']],
                         ['FAILED', 'SUCCESS', 'ROLLBACK', 'SKIPPED'])
        records = await d.sources(self.ids)
        self.assertEqual([records[s]['status'] for s in self.ids],
                         ['IN_PROGRESS', 'COMPLETED', 'IN_PROGRESS', 'ON_HOLD'])
        self.notify.assert_awaited_once()
        self.pm.assert_not_awaited()

    async def test_work_original_requires_permission(self):
        from app.routers.form_entries import router
        self.app.include_router(router, prefix='/forms')
        tid, eid = ObjectId(), ObjectId()
        await M.get_form_templates_collection().insert_one({'_id': tid, 'menu': 'Job'})
        await M.get_form_entries_collection().insert_one({'_id': eid, 'template_id': str(tid)})
        self.user.permissions.remove('job')
        for suffix in [f'?template_id={tid}', f'/{eid}', f'/{eid}/history/1', f'/{eid}/export-history']:
            result = await self.http.get('http://local/forms' + suffix)
            self.assertEqual(result.status_code, 403, suffix)


    async def make_work_documents(self):
        plan, result = str(ObjectId()), str(ObjectId())
        for entry, code, title in [(plan, 'JOB-PLAN-NONSERVICE', '작업계획서(서비스외)'),
                                   (result, 'JOB-RESULT', '작업결과서')]:
            template = ObjectId()
            await M.get_form_templates_collection().insert_one(
                {'_id': template, 'menu': 'Job', 'template_key': code, 'title': title})
            await M.get_form_entries_collection().insert_one({
                '_id': ObjectId(entry), 'template_id': str(template), 'created_at': d.now(),
                'data': {'기본': {'작업명': title + ' 테스트', '작업일': '2026-12-23'}},
                'linked_assets': [], 'version': 3,
            })
        return plan, result

    async def test_already_removed_sr_is_hidden_from_round_and_sr_schedule(self):
        sid = self.ids[0]
        await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {'sr_no': 'SR-2026-0004'}})
        await self.send('items', ids=[sid])
        doc = await d.get(KEY)
        doc['items'][0]['removed'] = True
        await d.save(doc, self.user, '대상 제외', 'SR-2026-0004')
        detail = (await self.http.get('/' + KEY)).json()
        self.assertEqual(detail['count'], 0)
        self.assertEqual(detail['items'], [])
        self.assertEqual(detail['history'][-1]['detail'], 'SR-2026-0004')
        self.assertEqual((await self.http.get('/sr/' + sid)).json(), [])
        await self.send('items', key=DEST, ids=[sid])
        self.assertEqual([r['id'] for r in (await self.http.get('/sr/' + sid)).json()], [DEST])

    async def test_unlink_sr_releases_only_this_assignment_and_preserves_originals(self):
        await self.setup_round()
        a, b = self.ids[:2]
        plan, result = await self.make_work_documents()
        await self.send('links', kind='PLAN', entry_id=plan, sr_ids=[a, b])
        await self.send('links', kind='RESULT', entry_id=result, plan_id=plan, sr_ids=[a, b])
        original = await d.requests().find_one({'_id': ObjectId(a)})
        await self.send(f'items/{a}', action='remove', reason='잘못 편성')
        doc = await d.get(KEY)
        self.assertTrue(d.find(doc, a)['removed'])
        self.assertIsNone(d.find(doc, a)['result'])
        self.assertNotIn(a, doc['active'])
        self.assertEqual(d.summary(doc)['count'], len(self.ids) - 1)
        detail = (await self.http.get('/' + KEY)).json()
        self.assertEqual([r['sr_id'] for r in detail['items']], self.ids[1:])
        self.assertEqual(doc['history'][-1]['action'], 'SR 연결 해제')
        self.assertIn('SR-0', doc['history'][-1]['detail'])
        self.assertIn('잘못 편성', doc['history'][-1]['detail'])
        self.assertEqual([(r['id'], r['sr_ids']) for r in doc['links']], [(plan, [b]), (result, [b])])
        self.assertEqual(d.link_targets(doc['links'][1]), {b: plan})
        self.assertEqual(await M.get_form_entries_collection().count_documents({}), 2)
        self.assertEqual(original, await d.requests().find_one({'_id': ObjectId(a)}))
        self.assertIsNone(d.find(await d.get(DEST), a))
        self.assertEqual([r['sr_id'] for r in (await self.http.get('/candidates')).json()['items']], [a])
        await self.send('items', ids=[a])
        doc = await d.get(KEY)
        self.assertIn(a, doc['active'])
        self.assertEqual(sum(row['sr_id'] == a for row in doc['items']), 1)
        self.assertTrue(all(a not in ref['sr_ids'] for ref in doc['links']))

    async def test_unlink_respects_ownership_and_keeps_confirmed_plan(self):
        await self.setup_round()
        a, b = self.ids[:2]
        await d.requests().update_one({'_id': ObjectId(b)}, {'$set': {'assignee_id': ObjectId()}})
        await self.send('schedule', lead_id='', start='2026-12-17T19:00', end='2026-12-17T20:30')
        await self.send('reports', kind='PLAN', action='refresh')
        await self.send('reports', kind='PLAN', action='confirm')
        saved = (await d.get(KEY))['reports'][0]
        self.user.permissions = ['sr', 'sr_operator']
        await self.send(f'items/{b}', 403, action='remove')
        await self.send(f'items/{a}', action='remove')
        self.assertEqual((await d.get(KEY))['reports'][0], saved)
        self.assertTrue((await self.http.get('/' + KEY)).json()['reports'][0]['stale'])
        self.user.permissions = ['sr', 'sr_manager']
        await self.send('reports', 409, kind='RESULT', action='draft')

    async def test_first_result_keeps_plan_when_adding_an_unplanned_sr(self):
        await self.setup_round()
        extra = self.ids[-1]
        await self.send(f'items/{extra}', action='remove')
        await self.send('reports', kind='PLAN', action='refresh')
        await self.send('reports', kind='PLAN', action='confirm')
        version = (await d.get(KEY))['version']
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('reports', 409, kind='RESULT', action='draft', version=version)
        await self.send('items', ids=[extra], reason='긴급 수정')
        await self.send('reports', kind='RESULT', action='refresh')
        plan, result = (await d.get(KEY))['reports']
        self.assertEqual([r['sr_id'] for r in plan['snapshot']['items']], self.ids[:-1])
        self.assertEqual(result['snapshot']['baseline'], plan['edition'])
        self.assertEqual(result['snapshot']['items'][-1]['added_reason'], '긴급 수정')

    async def test_result_unlink_preserves_plan_and_only_completes_remaining_targets(self):
        await self.setup_round()
        sid, other = self.ids[:2]
        plan, result = await self.make_work_documents()
        await self.send('links', kind='PLAN', entry_id=plan, sr_ids=[sid, other])
        await self.send('links', kind='RESULT', entry_id=result, plan_id=plan, sr_ids=[sid, other])
        await self.send('reports', kind='PLAN', action='refresh')
        await self.send('reports', kind='PLAN', action='confirm')
        signed = await d.get(KEY)
        await self.send('reports', kind='RESULT', action='draft',
                        notes={'after' + sid: '빼는 작업', 'after' + other: '남기는 작업'})
        self.assertTrue((await self.http.get('/' + KEY)).json()['can_record_results'])
        md = (await self.http.get(f'/{KEY}/reports/RESULT/1/md')).text
        self.assertIn('### (일시)', md)
        self.assertNotIn('계획 일시', md)
        self.assertIn('19:00 – 20:30 (약 1시간 30분 소요)', md)
        await self.send(f'items/{sid}', 409, action='remove', version=signed['version'])
        await self.send(f'items/{sid}', action='remove')
        await self.send(f'items/{sid}', 404, action='remove')
        doc = await d.get(KEY)
        self.assertEqual(doc['history'][-1]['action'], 'SR 연결 해제')
        self.assertIsNone(d.find(doc, sid)['result'])
        self.assertNotIn(sid, doc['active'])
        self.assertEqual([d.link_targets(r) for r in doc['links']], [{other: ''}, {other: plan}])
        self.assertEqual((await self.http.get('/sr/' + sid)).json(), [])
        detail = (await self.http.get('/' + KEY)).json()
        self.assertEqual([i['sr_id'] for i in detail['items']], self.ids[1:])
        self.assertEqual(detail['completion_count'], 3)
        draft = detail['reports'][-1]
        self.assertFalse(draft['stale'])
        self.assertEqual([i['sr_id'] for i in draft['snapshot']['items']], self.ids[1:])
        self.assertEqual(d.link_targets(draft['snapshot']['links'][0]), {other: plan})
        url = f'/{KEY}/reports/RESULT/1'
        with ZipFile(BytesIO((await self.http.get(url + '/hwpx')).content)) as archive:
            xml = archive.read('Contents/section0.xml').decode()
        for content in (str(draft['pages']), xml, (await self.http.get(url + '/md')).text):
            self.assertIn('남기는 작업', content)
            self.assertNotIn('빼는 작업', content)
        await self.send('reports', kind='RESULT', action='confirm')
        self.assertEqual((await d.get(KEY))['reports'][0], signed['reports'][0])
        records = await d.sources(self.ids)
        self.assertEqual([records[s]['status'] for s in self.ids], ['IN_PROGRESS'] + ['COMPLETED'] * 3)
        self.assertEqual(self.notify.await_count, 3)

    async def test_review_repeated_add_remove_and_legacy_skip(self):
        await self.setup_round()
        sid = self.ids[0]
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        await d.rounds().update_one({'_id': KEY}, {'$set': {
            'items.0.applied': True, 'items.0.result': {'outcome': 'SKIPPED', 'note': '기존 기록'}}})
        for _ in range(2):
            await self.send('items/' + sid, action='remove')
            self.assertEqual([r['sr_id'] for r in (await self.http.get('/candidates')).json()['items']], [sid])
            await self.send('items', ids=[sid])
            await self.send('items', 409, ids=[sid])
            detail = (await self.http.get('/' + KEY)).json()
            self.assertEqual(detail['count'], 4)
            draft = detail['reports'][-1]
            self.assertFalse(draft['stale'])
            self.assertEqual([i['sr_id'] for i in draft['snapshot']['items']], self.ids[1:] + [sid])
            self.assertIsNone(draft['snapshot']['items'][-1]['result'])
        await self.send('reports', kind='RESULT', action='confirm')
        await self.send('items/' + sid, 409, action='remove')

    async def test_review_unlink_requires_control_and_missing_plan_row_still_blocks_confirmation(self):
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        sid = self.ids[0]
        manager = self.user
        self.user = UserPublic(id=str(ObjectId()), email='other@example.com', permissions=['sr', 'sr_operator'])
        await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {'assignee_id': ObjectId(self.user.id)}})
        await self.send('items/' + sid, 403, action='remove')
        self.user = manager
        await d.rounds().update_one({'_id': KEY}, {'$pull': {'items': {'sr_id': sid}}})
        await self.send('reports', kind='RESULT', action='refresh')
        await self.send('reports', 422, kind='RESULT', action='confirm')
        self.notify.assert_not_awaited()

    async def test_review_membership_edits_do_not_accept_unrelated_source_changes(self):
        await self.setup_round()
        a, b = self.ids[:2]
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft', notes={'before' + b: '직접 작성'})
        await d.requests().update_one({'_id': ObjectId(b)}, {'$set': {'title': '다른 사람이 수정한 제목'}})
        await self.send('items/' + a, action='remove')
        await self.send('items', ids=[a])
        draft = (await self.http.get('/' + KEY)).json()['reports'][-1]
        self.assertTrue(draft['stale'])
        self.assertEqual(draft['notes']['before' + b], '직접 작성')
        self.assertNotIn('다른 사람이 수정한 제목', str(draft['snapshot']))
        await self.send('reports', 409, kind='RESULT', action='confirm')
        self.notify.assert_not_awaited()

    async def test_work_links_apply_only_to_selected_sr(self):
        await self.setup_round()
        plan, result = await self.make_work_documents()
        a, b = self.ids[:2]
        add = dict(kind='PLAN', entry_id=plan)
        await self.send('links', 422, **add, common=True)
        await self.send('links', 422, **add, sr_ids=[])
        await self.send('links', 422, **add, common=True, sr_ids=[a])
        await self.send('links', **add, sr_ids=[a])
        await self.send('links', 422, kind='RESULT', entry_id=result, plan_id=plan, sr_ids=[b])
        await self.send('links', **add, sr_ids=[b])
        await self.send('links', 422, **add, remove=True)
        await self.send('links', kind='RESULT', entry_id=result, plan_id=plan, sr_ids=[a])
        await self.send('links', kind='RESULT', entry_id=result, sr_ids=[b])
        paired = next(l for l in (await d.get(KEY))['links'] if l['id'] == result)
        self.assertEqual(d.link_targets(paired), {a: plan, b: ''})
        await self.send('reports', kind='PLAN', action='refresh')
        [shared] = (await d.get(KEY))['reports'][-1]['snapshot']['links']
        self.assertEqual(shared['sr_ids'], [a, b])
        await self.send('schedule', lead_id='', start='2026-12-17T19:00', end='2026-12-17T20:30')
        await d.requests().update_one({'_id': ObjectId(b)}, {'$set': {'assignee_id': ObjectId()}})
        self.user.permissions = ['sr', 'sr_operator', 'job']
        await self.send('links', 403, **add, sr_ids=[b], remove=True)
        await self.send('links', 403, **add, sr_ids=[a, b], remove=True)
        await self.send('links', **add, sr_ids=[a], remove=True)
        paired = next(l for l in (await d.get(KEY))['links'] if l['id'] == result)
        self.assertEqual(d.link_targets(paired), {a: '', b: ''})
        reverse = (await self.http.get('/documents/' + plan)).json()
        self.assertEqual(reverse[0]['numbers'], ['SR-1'])
        await self.send('links', **add, sr_ids=[a])
        await self.send('links', kind='RESULT', entry_id=result, plan_id=plan, sr_ids=[a])
        await self.send('links', kind='RESULT', entry_id=result, remove=True, sr_ids=[a])
        remaining = next(l for l in (await d.get(KEY))['links'] if l['id'] == result)
        self.assertEqual(remaining['sr_ids'], [b])
        self.assertFalse(remaining.get('plan_id'))
        self.assertFalse(remaining.get('plan_pairs'))
        self.assertEqual(await M.get_form_entries_collection().count_documents({}), 2)

    async def test_unassigned_legacy_links_do_not_attach_to_srs(self):
        await self.setup_round()
        plan, _ = await self.make_work_documents()
        await self.send('links', kind='PLAN', entry_id=plan, sr_ids=self.ids[:1])
        await d.rounds().update_one({'_id': KEY}, {'$set': {'links.0.common': True, 'links.0.sr_ids': []}})
        self.assertEqual((await self.http.get('/documents/' + plan)).json(), [])
        await self.send('reports', kind='PLAN', action='refresh')
        await self.send('reports', kind='PLAN', action='confirm')
        detail = (await self.http.get('/' + KEY)).json()
        self.assertEqual(detail['links'], [])
        self.assertEqual(detail['reports'][-1]['snapshot']['links'], [])
        self.assertFalse(detail['reports'][-1]['stale'])
        await self.send('reports', kind='RESULT', action='draft')

    async def test_existing_signed_plan_keeps_legacy_document(self):
        await self.setup_round()
        plan, _ = await self.make_work_documents()
        await self.send('links', kind='PLAN', entry_id=plan, sr_ids=self.ids[:1])
        await self.send('reports', kind='PLAN', action='refresh')
        await self.send('reports', kind='PLAN', action='confirm')
        await d.rounds().update_one({'_id': KEY}, {'$set': {
            'links.0.common': True, 'links.0.sr_ids': [],
            'reports.0.snapshot.links.0.common': True, 'reports.0.snapshot.links.0.sr_ids': [],
        }})
        detail = (await self.http.get('/' + KEY)).json()
        self.assertFalse(detail['reports'][0]['stale'])
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('links', 422, kind='PLAN', entry_id=plan, sr_ids=self.ids[:1])
        [signed] = (await d.get(KEY))['reports'][0]['snapshot']['links']
        self.assertEqual(signed['id'], plan)
        self.assertEqual(signed['sr_ids'], [])

    async def test_work_result_scope_reverse_lookup_and_frozen_copy(self):
        await self.setup_round()
        plan, result = await self.make_work_documents()
        await self.send('links', kind='PLAN', entry_id=plan, sr_ids=self.ids[:2])
        await self.send('reports', kind='PLAN', action='refresh')
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('links', kind='RESULT', entry_id=result, plan_id=plan, sr_ids=self.ids[:2])
        reverse = (await self.http.get('/documents/' + result)).json()
        self.assertEqual(reverse, [{'id': KEY, 'numbers': ['SR-0', 'SR-1']}])
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('reports', kind='RESULT', action='confirm')
        await M.get_form_entries_collection().update_one(
            {'_id': ObjectId(result)}, {'$set': {'version': 4, 'data.기본.작업명': '정정된 원본'}})
        detail = (await self.http.get('/'+KEY)).json()
        self.assertEqual(detail['links'][-1]['current']['title'], '정정된 원본')
        [frozen] = detail['reports'][-1]['snapshot']['links']
        self.assertEqual(frozen['plan_id'], plan)
        self.assertEqual(frozen['version'], 3)
        self.assertEqual(frozen['title'], '작업결과서 테스트')
        self.assertEqual(frozen['sr_ids'], self.ids[:2])

    async def test_inline_plan_fields_share_sr_keys_and_are_removed_on_confirmation(self):
        await self.setup_round()
        sid = self.ids[0]

        async def pages():
            plan = (await self.http.get('/' + KEY)).json()['reports'][0]
            return [part for page in plan['pages'] for part in page]

        blocks = await pages()
        tables = {b['style']: b for b in blocks if b['type'] == 'table'}
        services = tables['services']['edits']
        self.assertEqual(services['1']['2'][0]['key'], 'service' + sid)
        self.assertEqual(services['2']['2'][0]['key'], 'service' + self.ids[1])
        self.assertNotIn('0', services['1'])
        self.assertNotIn('1', tables['roles']['edits'])  # fixed coordinator
        self.assertEqual(tables['roles']['edits']['2']['2'], services['1']['2'])
        tasks = tables['tasks']['edits']['1']
        self.assertEqual([p['key'] for p in tasks['0'] if isinstance(p, dict)], ['service' + sid, 'slot' + sid])
        self.assertEqual([p['key'] for p in tasks['1'] if isinstance(p, dict)], ['summary' + sid, 'detail' + sid])
        self.assertNotIn('edits', tables['scores'])
        self.assertTrue(all('parts' not in b for b in blocks if b['type'] == 'purpose'))
        await self.send('reports', kind='PLAN', action='save', notes={
            'service' + sid: '변경한 서비스명', 'summary' + sid: '첫 줄\n둘째 줄', 'detail' + sid: '작업 상세',
            'sr_no' + sid: '변조', 'lead_name': '변조'})
        await self.send('reports', kind='PLAN', action='confirm')
        signed = await pages()
        self.assertFalse(any('edits' in b or 'parts' in b for b in signed))
        self.assertNotIn('변조', str(signed))
        table = next(b for b in signed if b.get('style') == 'tasks')
        self.assertEqual(table['rows'][1][0], '변경한 서비스명\n(19:00 – 20:30)')
        self.assertNotIn('SR-0', str(table))
        self.assertEqual(table['rows'][1][1], '- 첫 줄\n둘째 줄\n· 작업 상세')
        self.assertEqual(table['rows'][2][1], '- 작업 1')
        self.assertEqual((await d.requests().find_one({'_id': ObjectId(sid)}))['title'], '작업 0')

    async def test_default_workers_use_assignee_accounts_before_selection_and_freeze_on_confirm(self):
        a, b, c, last = self.ids
        self.user.full_name = '작성자'
        users = M.get_users_collection()
        accounts = [ObjectId(), ObjectId(), ObjectId()]
        for sid, uid, team, name in zip((a, b, c), accounts, ('운영팀', '구축팀', ''), ('이예시', '이예시', '최예시')):
            await users.insert_one({'_id': uid, 'full_name': name, 'team': team, 'email': sid + '@example.com'})
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {
                'related_system': '포털' if sid in (a, b) else '통계', 'assignee_name': name, 'assignee_id': uid}})
        await d.requests().update_one({'_id': ObjectId(last)}, {'$set': {
            'assignee_name': '이예시', 'assignee_id': None}})
        await self.setup_round()
        original = await d.get(KEY)
        detail = (await self.http.get('/' + KEY)).json()
        plan = detail['reports'][0]
        expected = ['(운영팀) 이예시', '(구축팀) 이예시', '최예시', '이예시']
        self.assertEqual([r['workers'] for r in plan['defaults']], expected)
        self.assertEqual(plan['systems'][0]['defaults']['workers'], '\n'.join(expected[:2]))
        self.assertEqual(plan['worker_ids'], {})
        self.assertFalse(plan['stale'])
        self.assertEqual(detail['items'][0]['assignee'], '이예시')
        self.assertEqual(await d.get(KEY), original)
        key = 'workers' + plan['systems'][0]['scope']
        await self.send('reports', kind='PLAN', action='save', worker_ids={key: [str(accounts[2])]})
        await self.send('reports', kind='PLAN', action='save', worker_ids={key: None})
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        result = (await self.http.get('/' + KEY)).json()['reports'][-1]
        self.assertEqual([r['workers'] for r in result['defaults']], expected)
        self.assertEqual(result['worker_ids'], {})
        await self.send('reports', kind='RESULT', action='confirm')
        await users.update_one({'_id': accounts[0]}, {'$set': {'team': '바뀐팀'}})
        for report in (await self.http.get('/' + KEY)).json()['reports']:
            url = f"/{KEY}/reports/{report['kind']}/1"
            with ZipFile(BytesIO((await self.http.get(url + '/hwpx')).content)) as archive:
                xml = archive.read('Contents/section0.xml').decode()
            for text in (str(report['pages']), xml, (await self.http.get(url + '/md')).text):
                self.assertIn(expected[0], text)
                self.assertIn(expected[1], text)
                self.assertNotIn('바뀐팀', text)
                self.assertNotIn('@example.com', text)

    async def test_default_document_workers_resolve_only_unique_names_and_respect_visibility(self):
        a = self.ids[0]
        await self.setup_round()
        plan, _ = await self.make_work_documents()
        await M.get_form_entries_collection().update_one({'_id': ObjectId(plan)}, {'$set': {
            'data.작업자 정보': [{'성함/직책': '김작업'}, {'성함/직책': '박동명'},
                          {'성함/직책': '외부인', '회사명': '협력사'}, {'성함/직책': '차단회원'}]}})
        await self.send('links', kind='PLAN', entry_id=plan, sr_ids=[a])
        await self.send('reports', kind='PLAN', action='refresh')
        # Account data becomes available after the draft already exists.
        await M.get_users_collection().insert_many([
            {'full_name': name, 'team': team, 'email': str(idx) + '@example.org', 'is_blocked': idx == 3}
            for idx, (name, team) in enumerate([('김작업', '기획팀'), ('박동명', '가팀'),
                                                ('박동명', '나팀'), ('차단회원', '다팀')])])
        draft = (await self.http.get('/' + KEY)).json()['reports'][0]
        self.assertEqual(draft['defaults'][0]['workers'], '(기획팀) 김작업\n박동명\n(협력사) 외부인\n차단회원')
        self.assertEqual(draft['defaults'][1]['workers'], '')
        self.assertFalse(draft['stale'])
        self.assertIn('(기획팀) 김작업', (await self.http.get(f'/{KEY}/reports/PLAN/1/md')).text)
        await self.send('reports', kind='PLAN', action='confirm')
        self.user.permissions.remove('job')
        self.assertNotIn('김작업', str((await self.http.get('/' + KEY)).json()['reports']))
        self.assertNotIn('김작업', (await self.http.get(f'/{KEY}/reports/PLAN/1/md')).text)

    async def test_multiple_backoffice_workers_follow_system_and_freeze_in_documents(self):
        a, b = self.ids[:2]
        await d.requests().update_many({'_id': {'$in': [ObjectId(a), ObjectId(b)]}},
                                       {'$set': {'related_system': '포털'}})
        await self.setup_round()
        ids = [ObjectId(), ObjectId(), ObjectId()]
        users = M.get_users_collection()
        await users.insert_many([{'_id': uid, 'email': f'user{i}@example.org',
                                  'team': team, 'full_name': name}
                                 for i, (uid, team, name) in enumerate(zip(
                                     ids, ['운영팀', '구축팀', ''], ['이예시', '이예시', '박예시']))])

        async def read():
            return (await self.http.get('/' + KEY)).json()['reports'][0]

        key = 'workers' + (await read())['systems'][0]['scope']
        await self.send('reports', kind='PLAN', action='save', worker_ids={key: list(map(str, ids))})
        selected = [str(ids[1]), str(ids[0]), str(ids[2])]
        await self.send('reports', kind='PLAN', action='save', worker_ids={key: [*selected, selected[0]]})
        await self.send('reports', kind='PLAN', action='refresh')
        expected = '(구축팀) 이예시\n(운영팀) 이예시\n박예시'
        for final in (False, True):
            if final:
                await self.send('reports', kind='PLAN', action='confirm')
                await users.update_one({'_id': ids[1]}, {'$set': {'team': '변경된 팀'}})
            report = await read()
            self.assertEqual(report['worker_ids'][key], selected)
            self.assertEqual(report['notes'][key], expected)
            tables = {p['style']: p['rows'] for page in report['pages'] for p in page if p.get('style')}
            self.assertEqual(tables['roles'][2][3], expected)
            self.assertEqual(tables['tasks'][1][2], expected)
            self.assertNotIn('이예시', tables['tasks'][2][2])
            res = await self.http.get(f'/{KEY}/reports/PLAN/1/hwpx')
            with ZipFile(BytesIO(res.content)) as archive:
                xml = archive.read('Contents/section0.xml').decode()
                for label in expected.splitlines():
                    self.assertEqual(xml.count(label), 2)
                positions = [xml.index(label) for label in expected.splitlines()]
                self.assertEqual(positions, sorted(positions))
                self.assertNotIn('user1@example.org', xml)
                self.assertNotIn('변경된 팀', xml)
        await self.send('reports', kind='PLAN', action='draft', reason='개정')
        amended = (await self.http.get('/' + KEY)).json()['reports'][1]
        self.assertEqual(amended['worker_ids'][key], selected)
        await self.send('reports', kind='PLAN', action='save', worker_ids={key: []})
        amended = (await self.http.get('/' + KEY)).json()['reports'][1]
        self.assertEqual(amended['notes'][key], '—')
        await self.send('reports', kind='PLAN', action='save', worker_ids={key: None})
        amended = (await self.http.get('/' + KEY)).json()['reports'][1]
        self.assertNotIn(key, amended['notes'])
        self.assertNotIn(key, amended['worker_ids'])
        self.assertEqual((await read())['notes'][key], expected)

    async def test_refresh_keeps_selected_workers_when_system_gains_or_loses_an_sr(self):
        a, b = self.ids[:2]
        await M.get_users_collection().update_one({'_id': ObjectId(self.user.id)},
                                                   {'$set': {'team': '운영팀', 'full_name': '김예시'}})
        await d.requests().update_one({'_id': ObjectId(a)}, {'$set': {'related_system': '포털'}})
        await self.setup_round()
        await d.requests().update_one({'_id': ObjectId(b)}, {'$set': {'related_system': '포털'}})
        await self.send('reports', kind='PLAN', action='refresh', worker_ids={'workers' + a: [self.user.id]})
        plan = (await self.http.get('/' + KEY)).json()['reports'][0]
        key = 'workers' + plan['systems'][0]['scope']
        self.assertNotEqual(key, 'workers' + a)
        self.assertEqual(plan['worker_ids'], {key: [self.user.id]})
        self.assertEqual(plan['notes'][key], '(운영팀) 김예시')
        await self.send(f'items/{a}', action='remove')
        await self.send('reports', kind='PLAN', action='refresh')
        plan = (await self.http.get('/' + KEY)).json()['reports'][0]
        self.assertEqual(plan['worker_ids'], {key: [self.user.id]})
        await self.send(f'items/{b}', action='remove')
        await self.send('reports', kind='PLAN', action='refresh', worker_ids={key: []})
        plan = (await self.http.get('/' + KEY)).json()['reports'][0]
        self.assertEqual(plan['worker_ids'], {})
        self.assertNotIn(key, plan['notes'])

    async def test_workers_require_valid_accounts_and_fields(self):
        await self.setup_round()
        key = 'workers' + self.ids[0]
        blocked = ObjectId()
        await M.get_users_collection().insert_one({'_id': blocked, 'full_name': '차단 사용자', 'is_blocked': True})
        for values in [{key: [str(blocked)]}, {key: [str(ObjectId())]}, {key: ['임의 이름']},
                       {'summary' + self.ids[0]: []}, {key: [self.user.id]}]:
            await self.send('reports', code=422, kind='PLAN', action='save', worker_ids=values)
        await self.send('reports', code=422, kind='PLAN', action='save', notes={key: '(팀) 임의 이름'})

    async def test_result_starts_with_plan_workers_but_can_be_changed_per_sr(self):
        a, b = self.ids[:2]
        await d.requests().update_many({'_id': {'$in': [ObjectId(a), ObjectId(b)]}},
                                       {'$set': {'related_system': '포털'}})
        await self.setup_round()
        await M.get_users_collection().update_one({'_id': ObjectId(self.user.id)},
                                                   {'$set': {'team': '운영팀', 'full_name': '김예시'}})
        second = ObjectId()
        await M.get_users_collection().insert_one({'_id': second, 'email': 'worker@example.org',
                                                   'team': '구축팀', 'full_name': '이예시'})
        selected = [self.user.id, str(second)]
        plan = (await self.http.get('/' + KEY)).json()['reports'][0]
        key = 'workers' + plan['systems'][0]['scope']
        await self.send('reports', kind='PLAN', action='confirm', worker_ids={key: selected})
        await self.send('reports', kind='RESULT', action='draft')
        await self.send('reports', kind='RESULT', action='save', worker_ids={'workers' + b: selected[::-1]})
        plan, result = (await self.http.get('/' + KEY)).json()['reports']
        self.assertEqual(plan['worker_ids'][key], selected)
        self.assertEqual(result['worker_ids']['workers' + a], selected)
        self.assertEqual(result['worker_ids']['workers' + b], selected[::-1])
        expected = '(운영팀) 김예시\n(구축팀) 이예시'
        rows = next(block['rows'] for block in result['pages'][0] if block.get('style') == 'services')
        self.assertEqual([row[-1] for row in rows[1:3]], [expected, ''])
        await self.send('reports', kind='RESULT', action='save', worker_ids={'workers' + b: []})
        plan, result = (await self.http.get('/' + KEY)).json()['reports']
        self.assertEqual(plan['notes'][key], expected)
        self.assertEqual(result['worker_ids']['workers' + a], selected)
        rows = next(block['rows'] for block in result['pages'][0] if block.get('style') == 'services')
        self.assertEqual([row[-1] for row in rows[1:3]], [expected, ''])

    async def test_result_target_merges_workers_without_merging_sr_descriptions(self):
        from xml.etree import ElementTree as ET
        a, b, c, other = self.ids
        for sid, system in [(a, '포털'), (b, '포털'), (c, '포털'), (other, '통계')]:
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {'related_system': system}})
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        await self.send('reports', kind='RESULT', action='draft')
        names = ['(운영팀) 김수현', '(구축팀) 김수현', '박지원']
        # Existing editions may have overlapping worker lists saved separately for each SR.
        await d.rounds().update_one({'_id': KEY}, {'$set': {
            'reports.1.notes.workers' + a: '\n'.join(names[:2]),
            'reports.1.notes.workers' + b: '\n'.join(names[1:]),
            'reports.1.notes.workers' + c: '—',
            'reports.1.notes.workers' + other: '정수진'}})
        for final in (False, True):
            if final:
                await self.send('reports', kind='RESULT', action='confirm')
            before = await d.get(KEY)
            result = (await self.http.get('/' + KEY)).json()['reports'][-1]
            listing = next(p for p in result['pages'][0] if p.get('style') == 'services')
            self.assertIn([1, 4, 3, 1], listing['merges'])
            self.assertNotIn([1, 3, 3, 1], listing['merges'])
            self.assertEqual([r[3] for r in listing['rows'][1:]], [f'- 작업 {i}' for i in range(4)])
            self.assertEqual([r[4] for r in listing['rows'][1:]], ['\n'.join(names), '', '', '정수진'])
            if not final:
                self.assertEqual(listing['edits']['1']['4'][0]['key'], 'workers' + result['systems'][0]['scope'])
                self.assertNotIn('4', listing['edits']['2'])
                self.assertEqual(listing['edits']['4']['4'][0]['key'], 'workers' + other)
            md = (await self.http.get(f'/{KEY}/reports/RESULT/1/md')).text
            response = await self.http.get(f'/{KEY}/reports/RESULT/1/hwpx')
            with ZipFile(BytesIO(response.content)) as archive:
                xml = archive.read('Contents/section0.xml')
            table = next(t for t in ET.fromstring(xml).findall('.//{*}tbl')
                         if any(v.text == '작업자' for v in t.findall('.//{*}t')))
            cell = table.findall('{*}tr')[1].findall('{*}tc')[-1]
            self.assertEqual(cell.find('{*}cellSpan').get('rowSpan'), '3')
            for name in names:
                self.assertEqual(md.count(name), 1)
                self.assertEqual(xml.decode().count(name), 1)
            self.assertEqual((await d.get(KEY))['reports'], before['reports'])

    async def test_plan_groups_all_three_tables_by_system_and_keeps_each_sr(self):
        a, b, c, e = self.ids
        for sid, system, worker in [(a, '포털', '담당 가'), (b, '통계', '담당 나'),
                                    (c, ' 포털 ', '담당 다'), (e, '포털', '담당 가')]:
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {
                'related_system': system, 'assignee_name': worker}})
        await self.setup_round()
        # Earlier drafts could have free text per SR before account selection was introduced.
        await d.rounds().update_one({'_id': KEY}, {'$set': {'reports.0.notes.workers'+c: '담당 다\n담당 가'}})
        await self.send('reports', kind='PLAN', action='save', notes={
            'detail'+a: '첫 작업 상세', 'summary'+b: '- (개선) 통계 조회', 'summary'+c: '둘째 작업', 'detail'+c: '둘째 작업 상세',
            'slot'+c: '20:00'})

        async def tables():
            plan = (await self.http.get('/' + KEY)).json()['reports'][0]
            self.assertEqual([r['sr_id'] for r in plan['snapshot']['items']], self.ids)
            return {p['style']: p for page in plan['pages'] for p in page if p['type'] == 'table'}

        draft = await tables()
        services = draft['services']['rows'][1:]
        roles = draft['roles']['rows'][2:]
        tasks = draft['tasks']['rows'][1:]
        self.assertEqual([r[2] for r in services], ['포털', '통계'])
        self.assertEqual([r[2] for r in roles], ['포털', '통계'])
        self.assertEqual([r[0].splitlines()[0] for r in tasks], ['포털', '통계'])
        self.assertEqual(services[0][3].splitlines(), ['- 작업 0', '- 둘째 작업', '- 작업 3'])
        self.assertEqual(services[1][3], '- (개선) 통계 조회')
        parts = draft['services']['edits']['1']['3']
        self.assertEqual([p['prefix'] for p in parts if isinstance(p, dict)], ['- '] * 3)
        self.assertEqual(tasks[0][1].splitlines(), ['- 작업 0', '· 첫 작업 상세', '- 둘째 작업', '· 둘째 작업 상세', '- 작업 3'])
        self.assertEqual(tasks[1][1], '- (개선) 통계 조회')
        detail_parts = draft['tasks']['edits']['1']['1']
        self.assertEqual([p['prefix'] for p in detail_parts if isinstance(p, dict)], ['- ', '· '] * 3)
        self.assertEqual(roles[0][3], '담당 가\n담당 다')
        self.assertEqual(tasks[0][2], roles[0][3])
        self.assertEqual(tasks[0][0].count('19:00 – 20:30'), 1)
        self.assertIn('20:00', tasks[0][0])
        self.assertNotIn('SR-', str(tasks))
        service = draft['services']['edits']['1']['2'][0]['key']
        self.assertEqual(draft['roles']['edits']['2']['2'][0]['key'], service)
        self.assertEqual(draft['tasks']['edits']['1']['0'][0]['key'], service)
        await self.send('reports', kind='PLAN', action='confirm', notes={service: '온라인 포털'})
        signed = await tables()
        self.assertEqual(signed['services']['rows'][1][3], services[0][3])
        for style, r, col in [('services', 1, 2), ('roles', 2, 2), ('tasks', 1, 0)]:
            self.assertEqual(signed[style]['rows'][r][col].splitlines()[0], '온라인 포털')
        response = await self.http.get(f'/{KEY}/reports/PLAN/1/hwpx')
        with ZipFile(BytesIO(response.content)) as archive:
            xml = archive.read('Contents/section0.xml').decode()
        self.assertEqual(xml.count('온라인 포털'), 3)
        self.assertNotIn('SR-', xml)
        self.assertEqual(xml.count('- 둘째 작업'), 2)
        self.assertNotIn('- - (개선)', xml)
        self.assertIn('· 둘째 작업 상세', xml)
        await self.send('reports', kind='RESULT', action='draft')
        result = (await self.http.get('/'+KEY)).json()['reports'][-1]
        self.assertEqual([s['sr_ids'] for s in result['systems']], [[a, c, e], [b]])
        portal, stats = [p for p in result['pages'][1] if p.get('style') == 'comparison']
        for comparison, ids in [(portal, [a, c, e]), (stats, [b])]:
            self.assertEqual(comparison['rows'][0], ['작업 전 (없을 경우 생략)', '작업 후'])
            self.assertEqual(len(comparison['rows']), len(ids) + 1)
            for index, sid in enumerate(ids, 1):
                fields = comparison['edits'][str(index)]
                for col, name in [('0', 'before'), ('1', 'after')]:
                    self.assertEqual(len(fields[col]), 1)
                    self.assertEqual(fields[col][0]['key'], name + sid)
                    self.assertEqual(fields[col][0]['prefix'], '- ')
        listing, sign = [p for p in result['pages'][0] if p['type'] == 'table']
        self.assertEqual([r[2] for r in listing['rows'][1:]], ['온라인 포털', '', '', '통계'])
        self.assertEqual([r[0] for r in sign['rows'][1:]], ['온라인 포털', '통계'])
        self.assertIn([1, 2, 3, 1], listing['merges'])
        self.assertFalse(sign['merges'])
        self.assertEqual(listing['rows'][2][3], '- 둘째 작업')
        self.assertEqual(listing['rows'][4][3], '- (개선) 통계 조회')
        self.assertEqual(listing['edits']['2']['3'][0]['key'], 'summary' + c)
        scope = result['systems'][0]['scope']
        self.assertEqual(sign['edits']['1']['1'][0]['key'], 'check' + scope)
        self.assertEqual(sign['edits']['1']['2'][0]['key'], 'reviewer' + scope)
        self.assertEqual(sign['edits']['2']['1'][0]['key'], 'check' + b)
        self.assertNotIn('SR-', str(result['pages']))
        await self.send('reports', kind='RESULT', action='save', notes={
            'service'+scope: '통합 서비스', 'category'+scope: '유료 서비스',
            'check'+scope: '통합 확인', 'reviewer'+scope: '서비스 담당', 'check'+b: '통계 확인',
            'before'+c: '변경 전', 'after'+c: '변경 후'})
        md = (await self.http.get(f'/{KEY}/reports/RESULT/1/md')).text
        self.assertEqual(md.count('### 통합 서비스'), 1)
        self.assertEqual(md.count('| 작업 전 (없을 경우 생략) | 작업 후 |'), 2)
        self.assertIn('| - 변경 전 | - 변경 후 |', md)
        self.assertEqual(md.count('- 둘째 작업'), 1)
        self.assertNotIn('둘째 작업', md.split('## 서비스별 배포 결과')[1])
        self.assertNotIn('SR-', md)
        self.assertIn('| 통합 서비스 | 통합 확인 | 서비스 담당 |  |', md)
        for expected in ['통계 확인', '유료 서비스']:
            self.assertIn(expected, md)

    async def test_one_confirmation_per_service_preserves_legacy_edits_and_revisions(self):
        from xml.etree import ElementTree as ET
        a, b, c, e = self.ids
        await d.requests().update_many({'_id': {'$in': [ObjectId(sid) for sid in self.ids]}},
                                       {'$set': {'related_system': '포털', 'reviewer_name': '담당자'}})
        await self.review()
        await self.send(f'items/{e}/move', target=DEST, reason='연기')
        await self.send('reports', kind='RESULT', action='draft')

        async def sign():
            report = (await self.http.get('/' + KEY)).json()['reports'][-1]
            return next(p for p in report['pages'][0] if p.get('style') == 'sign')

        table = await sign()
        self.assertEqual(table['rows'][1:], [['포털', '', '담당자', '']])
        check = table['edits']['1']['1'][0]['key']
        reviewer = table['edits']['1']['2'][0]['key']
        legacy = {'check'+a: '조회 확인', 'check'+b: '조회 확인', 'check'+c: '저장 확인',
                  'reviewer'+a: '이담당', 'reviewer'+c: '이담당'}
        await d.rounds().update_one({'_id': KEY}, {'$set': {
            'reports.1.notes.' + key: value for key, value in legacy.items()}})
        self.assertEqual((await sign())['rows'][1:], [['포털', '조회 확인\n저장 확인', '이담당', '']])
        await self.send('reports', kind='RESULT', action='confirm')
        original = await d.get(KEY)
        self.assertEqual((await sign())['rows'][1:], [['포털', '조회 확인\n저장 확인', '이담당', '']])
        self.assertEqual(await d.get(KEY), original)
        await self.send('reports', kind='RESULT', action='draft', reason='확인 내용 정정')
        await self.send('reports', kind='RESULT', action='save', notes={check: '정상 확인', reviewer: '김담당'})
        await self.send('reports', kind='RESULT', action='refresh')
        self.assertEqual((await sign())['rows'][1:], [['포털', '정상 확인', '김담당', '']])
        await self.send('reports', kind='RESULT', action='confirm')
        hwpx = await self.http.get(f'/{KEY}/reports/RESULT/2/hwpx')
        with ZipFile(BytesIO(hwpx.content)) as archive:
            tables = ET.fromstring(archive.read('Contents/section0.xml')).findall('.//{*}tbl')
        sign_table = next(t for t in tables if any(v.text == '서명' for v in t.findall('.//{*}t')))
        header, row = sign_table.findall('{*}tr')
        self.assertEqual(len(header.findall('{*}tc')), 4)
        self.assertEqual([''.join(v.text or '' for v in cell.findall('.//{*}t'))
                          for cell in row.findall('{*}tc')], ['포털', '정상 확인', '김담당', ''])
        self.assertEqual((await d.get(KEY))['reports'][1], original['reports'][1])

    async def test_result_comparison_formatting_images_and_legacy_notes(self):
        from PIL import Image
        a, b = self.ids[:2]
        await d.requests().update_many({'_id': {'$in': [ObjectId(a), ObjectId(b)]}},
                                       {'$set': {'related_system': '포털'}})
        await self.review()
        await self.send('reports', kind='RESULT', action='draft')
        url = f'/api/uploads/pm/{uuid4().hex}.png'
        await self.send('reports', kind='RESULT', action='save', notes={
            'service'+a: '포털 기존 편집', 'before'+a: f'**지연**\n![]({url}#width=40)',
            'after'+a: f'· 개선\n![]({url})', 'after'+b: '![외부](https://example.org/img.png)',
            'summary'+a: '- 조회', 'reviewer'+b: '검토자'})
        await self.send('reports', kind='RESULT', action='refresh')
        sample = BytesIO()
        Image.new('RGB', (80, 50), 'white').save(sample, format='PNG')
        with patch('app.services.work_documents.local_image', return_value=sample.getvalue()) as read:
            md = (await self.http.get(f'/{KEY}/reports/RESULT/1/md')).text
            hwpx = await self.http.get(f'/{KEY}/reports/RESULT/1/hwpx')
        with ZipFile(BytesIO(hwpx.content)) as archive:
            xml = archive.read('Contents/section0.xml').decode()
        self.assertEqual([call.args[0] for call in read.call_args_list], [url] * 4)
        self.assertEqual(xml.count('<hp:pic '), 2)
        self.assertIn('- **지연**', md)
        self.assertIn('![작업 전]', md)
        self.assertIn('![작업 후]', md)
        for output in (md, xml):
            for text in ['포털 기존 편집', '· 개선', '검토자', '성공 19:14', '성공 19:15']:
                self.assertIn(text, output)
            for text in ['- · 개선', '- - 조회', '- ![작업 후]', 'https://example.org', 'SR-']:
                self.assertNotIn(text, output)

    async def test_markdown_in_service_notes_survives_edit_and_is_formatted_in_hwpx(self):
        from xml.etree import ElementTree as ET
        await self.setup_round()
        sid = self.ids[0]
        notes = {'summary'+sid: '(개선) **조회 성능** 향상',
                 'detail'+sid: '1. *조회* 확인\n2. ~~기존~~ `코드` 점검\n\n- 검증 완료'}
        await self.send('reports', kind='PLAN', action='save', notes=notes)
        plan = (await self.http.get('/'+KEY)).json()['reports'][0]
        self.assertEqual({key: plan['notes'][key] for key in notes}, notes)
        for final in (False, True):
            if final:
                await self.send('reports', kind='PLAN', action='confirm')
            response = await self.http.get(f'/{KEY}/reports/PLAN/1/hwpx')
            with ZipFile(BytesIO(response.content)) as archive:
                root = ET.fromstring(archive.read('Contents/section0.xml'))
                header = ET.fromstring(archive.read('Contents/header.xml'))
            styles = {s.get('id'): s for s in header.findall('.//{*}charPr')}
            runs = root.findall('.//{*}run')
            content = ''.join(t.text or '' for t in root.findall('.//{*}t'))
            self.assertEqual(content.count('- (개선) 조회 성능 향상'), 2)
            self.assertIn('1. 조회 확인2. 기존 코드 점검', content)
            self.assertIn('- 검증 완료', content)
            for token in ('**', '~~', '`코드`'):
                self.assertNotIn(token, content)
            for word, style in [('조회 성능', 'bold'), ('조회', 'italic'), ('기존', 'strikeout')]:
                run = next(r for r in runs if r.findtext('{*}t') == word)
                self.assertIsNotNone(styles[run.get('charPrIDRef')].find('{*}'+style))

    async def test_markdown_download_uses_selected_edition_and_preserves_table_cells(self):
        from markdown_it import MarkdownIt
        from urllib.parse import unquote

        await self.setup_round()
        sid = self.ids[0]
        await self.send('reports', kind='PLAN', action='save', notes={
            'summary' + sid: '(개선) **통계 조회**', 'service' + sid: '신청 | 조회',
            'detail' + sid: '기준 변경\n1. 확인\n2. `코드`와 ~~이전~~ <img src="x">',
        })
        url = f'/{KEY}/reports/PLAN/1/md'
        for state in ('초안', '확정'):
            if state == '확정':
                await self.send('reports', kind='PLAN', action='confirm')
                await self.send('reports', kind='PLAN', action='draft', reason='내용 수정',
                                notes={'summary' + sid: '개정 후 설명'})
            res = await self.http.get(url)
            self.assertEqual(res.status_code, 200)
            self.assertIn('text/markdown', res.headers['content-type'])
            self.assertIn('no-store', res.headers['cache-control'])
            self.assertIn(f'배포 계획서 (1판 {state}).md', unquote(res.headers['content-disposition']))
            text = res.content.decode('utf-8')
            self.assertTrue(text.startswith('# '))
            self.assertEqual(text.count('- (개선) **통계 조회**'), 2)
            self.assertIn('· 기준 변경<br>1. 확인<br>2. `코드`와 ~~이전~~', text)
            self.assertIn('서비스 기능별 우선순위', text)
            self.assertNotIn('개정 후 설명', text)
            self.assertNotIn('작업계획서 ·', text)
            html = MarkdownIt('commonmark').enable(['table', 'strikethrough']).render(text)
            self.assertIn('<td>신청 | 조회</td>', html)
            self.assertIn('<strong>통계 조회</strong>', html)
            self.assertNotIn('<img src="x">', html)
        self.assertIn('개정 후 설명', (await self.http.get(f'/{KEY}/reports/PLAN/2/md')).text)
        self.assertEqual((await self.http.get(f'/{KEY}/reports/PLAN/3/md')).status_code, 404)
        self.assertEqual((await self.http.get(url + '?version=1')).status_code, 409)

    async def test_plan_detail_uploads_appear_in_order_in_preview_hwpx_and_md(self):
        from markdown_it import MarkdownIt
        from PIL import Image
        from pathlib import Path
        from tempfile import TemporaryDirectory
        await self.setup_round()
        sid = self.ids[0]
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch('app.services.work_documents.UPLOAD_ROOT', root))
        (root / 'pm').mkdir()
        files = [uuid4().hex + suffix for suffix in ('.png', '.jpg')]
        for name in files:
            Image.new('RGB', (80, 32), 'blue').save(root / 'pm' / name)
        first, second = [f'/api/uploads/pm/{name}' for name in files]
        detail = f'조회 전\n![첫 화면]({first})\n**조회 후**![]({second})\n완료'
        await self.send('reports', kind='PLAN', action='save', notes={'detail' + sid: detail})
        for final in (False, True):
            if final:
                await self.send('reports', kind='PLAN', action='confirm')
            plan = (await self.http.get('/' + KEY)).json()['reports'][0]
            self.assertEqual(plan['notes']['detail' + sid], detail)
            tasks = next(block for page in plan['pages'] for block in page if block.get('style') == 'tasks')
            self.assertIn({'field': 'detail', 'text': detail, 'prefix': '· '}, tasks['markdown']['1']['1'])
            res = await self.http.get(f'/{KEY}/reports/PLAN/1/hwpx')
            with ZipFile(BytesIO(res.content)) as archive:
                xml = archive.read('Contents/section0.xml').decode()
                self.assertTrue(any(name.startswith('BinData/') for name in archive.namelist()))
                self.assertEqual(xml.count('<hp:pic '), 2)
                self.assertLess(xml.index('조회 전'), xml.index('<hp:pic '))
                self.assertLess(xml.index('<hp:pic '), xml.index('조회 후'))
                self.assertLess(xml.index('조회 후'), xml.rindex('<hp:pic '))
                self.assertLess(xml.rindex('<hp:pic '), xml.index('완료', xml.rindex('<hp:pic ')))
                self.assertNotIn('/api/uploads', xml)
            md = (await self.http.get(f'/{KEY}/reports/PLAN/1/md')).text
            self.assertEqual(md.count('data:image/png;base64,'), 2)
            self.assertLess(md.index('조회 전'), md.index('![세부사항 이미지][image-1]'))
            self.assertLess(md.index('![세부사항 이미지][image-1]'), md.index('**조회 후**'))
            self.assertLess(md.index('**조회 후**'), md.index('![세부사항 이미지][image-2]'))
            self.assertNotIn('/api/uploads', md)
            rendered = MarkdownIt('commonmark').enable('table').render(md)
            self.assertEqual(rendered.count('<img src="data:image/png;base64,'), 2)

    async def test_plan_image_width_is_per_occurrence_and_preserves_aspect_ratio(self):
        from base64 import b64decode
        from xml.etree import ElementTree as ET
        from PIL import Image

        await self.setup_round()
        url = f'/api/uploads/pm/{uuid4().hex}.png'
        key = 'detail' + self.ids[0]
        text = f'![전체]({url})\n![축소]({url}#width=50)\n![]({url}#width=125)'
        await self.send('reports', kind='PLAN', action='save', notes={key: text})
        photo = BytesIO()
        Image.new('RGB', (480, 240), 'blue').save(photo, format='PNG')
        for final in (False, True):
            if final:
                await self.send('reports', kind='PLAN', action='confirm')
            plan = (await self.http.get('/' + KEY)).json()['reports'][0]
            self.assertEqual(plan['notes'][key], text)
            with patch('app.services.work_documents.local_image', return_value=photo.getvalue()) as read:
                res = await self.http.get(f'/{KEY}/reports/PLAN/1/hwpx')
                self.assertEqual([call.args[0] for call in read.call_args_list], [url, url])
            with ZipFile(BytesIO(res.content)) as archive:
                xml = archive.read('Contents/section0.xml')
                self.assertNotIn(b'#width', xml)
                orig, small = ET.fromstring(xml).findall('.//{*}pic/{*}sz')
                for dim in ('width', 'height'):
                    self.assertAlmostEqual(int(small.get(dim)), int(orig.get(dim)) / 2, delta=1)
            with patch('app.services.work_documents.local_image', return_value=photo.getvalue()):
                md = (await self.http.get(f'/{KEY}/reports/PLAN/1/md')).text
            sizes = []
            for line in md.splitlines():
                if line.startswith('[image-'):
                    with Image.open(BytesIO(b64decode(line.split('base64,')[1]))) as embedded:
                        sizes.append(embedded.size)
            self.assertEqual(sizes, [(480, 240), (240, 120)])

    async def test_only_plan_detail_uploads_are_read_for_markdown_images(self):
        await self.setup_round()
        sid = self.ids[0]
        url = f'/api/uploads/pm/{uuid4().hex}.png'
        await self.send('reports', kind='PLAN', action='save', notes={
            'summary' + sid: f'![요약]({url})',
            'detail' + sid: f'![외부](https://example.org{url}) ![다른 경로](/api/uploads/form_entries/a.png) ![누락]({url})',
        })
        with patch('app.services.work_documents.local_image', side_effect=ValueError) as read:
            res = await self.http.get(f'/{KEY}/reports/PLAN/1/hwpx')
            read.assert_called_once_with(url)
        with ZipFile(BytesIO(res.content)) as archive:
            xml = archive.read('Contents/section0.xml').decode()
            self.assertEqual(xml.count('이미지 확인 불가'), 1)
            self.assertNotIn('<hp:pic ', xml)
        with patch('app.services.work_documents.local_image', side_effect=ValueError) as read:
            md = (await self.http.get(f'/{KEY}/reports/PLAN/1/md')).text
            read.assert_called_once_with(url)
            self.assertEqual(md.count('이미지 확인 불가'), 1)
            self.assertNotIn('example.org', md)
            self.assertNotIn('/api/uploads', md)

    async def test_plan_category_follows_the_displayed_service_not_sr_impact(self):
        for sid, name in zip(self.ids, ['CONNECT', '암임상데이터통합시스템', 'CONNECT', '테스트 포털']):
            await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {
                'related_system': name, 'impact_scope': 'EXTERNAL_SERVICE'}})
        await self.setup_round()

        async def read():
            plan = (await self.http.get('/'+KEY)).json()['reports'][0]
            rows = next(p['rows'] for p in plan['pages'][0] if p.get('style') == 'services')
            return plan, [r[1] for r in rows[1:]]

        draft, categories = await read()
        self.assertEqual(categories, ['대국민 포털', '내부 포털', '—'])
        self.assertEqual([s['defaults']['category'] for s in draft['systems']], ['대국민 포털', '내부 포털', ''])
        scope = draft['systems'][0]['scope']
        b = self.ids[1]
        await self.send('reports', kind='PLAN', action='save', notes={
            'service'+scope: '분석환경 서비스', 'service'+b: 'Jenkins', 'category'+b: '내부 포털'})
        saved, categories = await read()
        self.assertEqual(categories, ['유료 서비스', '내부 포털', '—'])
        self.assertEqual(saved['systems'][1]['defaults']['category'], '관리용 서비스')
        self.assertNotIn('category'+scope, saved['notes'])
        await self.send('reports', kind='PLAN', action='refresh', notes={'category'+b: ''})
        await self.send('reports', kind='PLAN', action='confirm')
        self.assertEqual((await read())[1], ['유료 서비스', '관리용 서비스', '—'])
        await self.send('reports', kind='RESULT', action='draft')
        result = (await self.http.get('/'+KEY)).json()['reports'][-1]
        rows = next(p['rows'] for p in result['pages'][0] if p.get('style') == 'services')
        self.assertEqual([r[1] for r in rows[1:]], ['유료 서비스', '', '관리용 서비스', '—'])

    async def test_confirmed_category_is_preserved_and_revision_uses_current_appendix(self):
        await d.requests().update_one({'_id': ObjectId(self.ids[0])}, {'$set': {
            'related_system': '환류정보시스템', 'impact_scope': 'EXTERNAL_SERVICE'}})
        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')

        async def categories():
            reports = (await self.http.get('/'+KEY)).json()['reports']
            return [next(t['rows'][1][1] for t in r['pages'][0] if t.get('style') == 'services')
                    for r in reports]

        with patch.object(forms, 'service_category', return_value='변경된 분류'):
            self.assertEqual(await categories(), ['내부 포털'])
        await d.rounds().update_one({'_id': KEY}, {'$unset': {'reports.0.categories': ''}})
        await self.send('reports', kind='PLAN', action='draft', reason='서비스 분류 반영')
        self.assertEqual(await categories(), ['대외 서비스', '내부 포털'])

    async def test_plan_system_edits_survive_reordering_and_removing_a_member(self):
        a, b = self.ids[:2]
        await d.requests().update_many({'_id': {'$in': [ObjectId(a), ObjectId(b)]}},
                                       {'$set': {'related_system': '포털'}})
        await self.setup_round()

        async def plan():
            return (await self.http.get('/' + KEY)).json()['reports'][0]

        first = await plan()
        self.assertEqual(len(first['systems']), 3)  # 두 건은 시스템 미지정
        scope = first['systems'][0]['scope']
        await M.get_users_collection().update_one({'_id': ObjectId(self.user.id)},
                                                   {'$set': {'full_name': '김예시', 'team': '운영팀'}})
        await self.send('reports', kind='PLAN', action='save', worker_ids={'workers'+scope: [self.user.id]},
                        notes={'service'+scope: '운영 포털', 'summary'+b: '두 번째 요청 수정'})
        await self.send(f'items/{b}', action='order', position=1, document_note='해당 없음')
        await self.send('reports', kind='PLAN', action='refresh')
        self.assertEqual((await plan())['systems'][0]['scope'], scope)
        await self.send(f'items/{a}', action='remove')
        await self.send('reports', kind='PLAN', action='refresh')
        tasks = next(s for s in (await plan())['pages'][1] if s.get('style') == 'tasks')
        self.assertEqual(tasks['rows'][1], ['운영 포털\n(19:00 – 20:30)', '- 두 번째 요청 수정', '(운영팀) 김예시'])
        self.assertEqual(tasks['edits']['1']['1'][0]['key'], 'summary'+b)

    async def test_inline_result_keeps_actuals_and_signatures_read_only(self):
        await self.review()
        await self.send('reports', kind='RESULT', action='draft')
        result = (await self.http.get('/' + KEY)).json()['reports'][-1]
        blocks = [b for page in result['pages'] for b in page]
        services = next(b for b in blocks if b.get('style') == 'services')
        summary, status = services['edits']['1']['3']
        self.assertEqual(summary['key'], 'summary' + self.ids[0])
        self.assertIn('성공 19:14', status)
        sign = next(b for b in blocks if b.get('style') == 'sign')
        self.assertNotIn('3', sign['edits']['1'])
        self.assertEqual(sign['edits']['1']['1'][0]['key'], 'check' + self.ids[0])
        comparison = [b for b in blocks if b.get('style') == 'comparison'][2]
        self.assertEqual(comparison['rows'][0], ['작업 전 (없을 경우 생략)', '작업 후'])
        self.assertEqual(len(comparison['rows']), 2)
        self.assertFalse(comparison['merges'])
        self.assertEqual(comparison['edits']['1']['0'][0]['key'], 'before' + self.ids[2])
        after, = comparison['edits']['1']['1']
        self.assertEqual(after['key'], 'after' + self.ids[2])
        self.assertEqual(comparison['rows'][1], ['', ''])
        self.assertNotIn('summary', str(comparison))
        self.assertIn('복구 · 정상', services['rows'][3][3])
        self.assertIn('후속 조치 · 원인 분석', services['rows'][3][3])
        self.assertEqual([b['type'] for b in result['pages'][1][-2:]], ['table', 'stamp'])
        res = await self.http.get(f'/{KEY}/reports/RESULT/1/hwpx')
        with ZipFile(BytesIO(res.content)) as archive:
            xml = archive.read('Contents/section0.xml').decode()
            self.assertNotIn('종합 의견', xml)
            self.assertIn('복구 · 정상', xml)

    async def test_procedure_section_only_survives_in_previously_signed_plans(self):
        await self.setup_round()
        old = dict(prepare='백업', impact='중단 없음', verify='조회', rollback='원복')
        path = {'_id': KEY}
        legacy = {'$set': {'reports.0.notes.' + k: v for k, v in old.items()}}
        await d.rounds().update_one(path, legacy)

        async def plans():
            return (await self.http.get('/' + KEY)).json()['reports']

        draft, = await plans()
        self.assertFalse(old.keys() & draft['notes'].keys())
        self.assertNotIn('배포 절차 및 영향', str(draft['pages']))
        await self.send('reports', kind='PLAN', action='confirm', notes=old)
        self.assertFalse(old.keys() & (await d.get(KEY))['reports'][0]['notes'].keys())

        await d.rounds().update_one(path, legacy)
        await self.send('reports', kind='PLAN', action='draft', reason='대상 변경')
        await self.send('reports', kind='PLAN', action='confirm')
        previous, revised = await plans()
        self.assertIn('배포 절차 및 영향', str(previous['pages']))
        self.assertNotIn('배포 절차 및 영향', str(revised['pages']))
        self.assertIn('주요 작업 요약', str(revised['pages']))

    async def test_plan_purpose_applies_to_drafts_and_confirmed_editions(self):
        await self.setup_round()
        old = '기존에 직접 작성한 목적'
        await d.rounds().update_one({'_id': KEY}, {'$set': {'reports.0.notes.purpose': old}})

        async def purposes():
            reports = (await self.http.get('/' + KEY)).json()['reports']
            return [[b['text'] for b in r['pages'][0] if b['type'] == 'purpose'] for r in reports]

        standard = ['- 오류가 발생 되거나 발생 가능성이 있는 기능', '- 서비스 기능이나 성능 향상 등의 개선']
        self.assertEqual(await purposes(), [standard])
        md = (await self.http.get(f'/{KEY}/reports/PLAN/1/md')).text
        self.assertEqual(md.split('### (목적)')[1].split('###')[0].strip().split('\n\n'), standard)
        await self.send('reports', kind='PLAN', action='save', notes={'purpose': old, 'writer': '운영팀'})
        await self.send('reports', kind='PLAN', action='confirm', notes={'purpose': old})
        plan = (await d.get(KEY))['reports'][0]
        self.assertEqual(plan['notes']['purpose'], PURPOSE['PLAN'])
        self.assertEqual(plan['notes']['writer'], '운영팀')

        # 기존 확정본을 다시 열거나 출력해도 원본과 이력은 변경하지 않는다.
        await d.rounds().update_one({'_id': KEY}, {'$set': {'reports.0.notes.purpose': old}})
        original = await d.get(KEY)
        self.assertEqual(await purposes(), [standard])
        plan = (await self.http.get('/' + KEY)).json()['reports'][0]
        self.assertEqual(plan['notes']['purpose'], PURPOSE['PLAN'])
        self.assertEqual(plan['notes']['writer'], '운영팀')
        md = (await self.http.get(f'/{KEY}/reports/PLAN/1/md')).text
        hwpx = await self.http.get(f'/{KEY}/reports/PLAN/1/hwpx')
        with ZipFile(BytesIO(hwpx.content)) as archive:
            xml = archive.read('Contents/section0.xml').decode()
        for content in (md, xml):
            self.assertNotIn(old, content)
            for line in standard:
                self.assertIn(line, content)
        self.assertEqual(await d.get(KEY), original)
        await self.send('reports', kind='PLAN', action='draft', reason='일정 수정')
        self.assertEqual(await purposes(), [standard, standard])

    async def test_result_layout_applies_to_drafts_and_confirmed_editions(self):
        expected = '정기 배포 결과를 서비스 담당자와 공유하여 배포 후 발생할 수 있는 장애 및 신규 기능 관련 오류에 신속히 대응하고자 함'
        await self.review()
        await self.send(f'items/{self.ids[-1]}/move', target=DEST, reason='연기')
        summary = {'opinion': '회차 총평', 'incidents': '회차 특이사항', 'followup': '회차 후속조치'}
        await self.send('reports', kind='RESULT', action='draft', notes=summary)
        draft = (await self.http.get('/' + KEY)).json()['reports'][-1]
        self.assertFalse(summary.keys() & draft['notes'].keys())
        self.assertEqual([b['text'] for b in draft['pages'][0] if b['type'] == 'purpose'], ['- ' + expected])
        await self.send('reports', kind='RESULT', action='confirm')
        await d.rounds().update_one({'_id': KEY}, {'$set': {
            'reports.0.notes.purpose': '이전 계획 목적',
            **{'reports.1.notes.' + k: v for k, v in summary.items()},
            'reports.1.notes.purpose': '이전 결과 목적'}})
        original = await d.get(KEY)
        plan, result = (await self.http.get('/' + KEY)).json()['reports']
        self.assertEqual(plan['notes']['purpose'], PURPOSE['PLAN'])
        self.assertEqual(result['notes']['purpose'], expected)
        self.assertFalse(summary.keys() & result['notes'].keys())
        self.assertEqual([b['text'] for b in result['pages'][0] if b['type'] == 'purpose'], ['- ' + expected])
        for report in (draft, result):
            labels = [b['text'].split('  ')[0] for b in report['pages'][0] if b['type'] == 'label']
            self.assertEqual(labels[:3], ['○ (목적)', '○ (일시)', '○ (대상)'])
        md = (await self.http.get(f'/{KEY}/reports/RESULT/1/md')).text
        hwpx = await self.http.get(f'/{KEY}/reports/RESULT/1/hwpx')
        with ZipFile(BytesIO(hwpx.content)) as archive:
            xml = archive.read('Contents/section0.xml').decode()
        for content in (md, xml):
            self.assertIn('- ' + expected, content)
            self.assertNotIn('이전 결과 목적', content)
            for label in ('(목적)', '(일시)', '(대상)'):
                self.assertIn(label, content)
        for content in (str(draft['pages']), str(result['pages']), md, xml):
            for removed in ('계획 대비 실적', '기준 계획 1판', '전체 배포 성공', '종합 의견', '특이 사항', *summary.values()):
                self.assertNotIn(removed, content)
            self.assertIn('성공 19:14', content)
            self.assertIn('복구 · 정상', content)
            self.assertIn('후속 조치 · 원인 분석', content)
        self.assertEqual(await d.get(KEY), original)

    async def test_plan_links_and_missing_reasons_stay_in_back_office(self):
        await self.setup_round()
        plan, _ = await self.make_work_documents()
        title = '테스트 서버 로그 보관 설정 변경 계획서'
        await M.get_form_entries_collection().update_one({'_id': ObjectId(plan)}, {'$set': {
            'data.기본.작업명': title,
            'data.개발 내용': [{'세부 작업 내용': '보관 기간 설정 변경'}]}})
        await self.send('links', kind='PLAN', entry_id=plan, sr_ids=self.ids[:2])
        await self.send('reports', kind='PLAN', action='refresh')
        for final in (False, True):
            if final:
                await self.send('reports', kind='PLAN', action='confirm')
            detail = (await self.http.get('/' + KEY)).json()
            report = detail['reports'][0]
            self.assertEqual(report['final'], final)
            self.assertEqual(detail['links'][0]['title'], title)
            self.assertEqual(report['snapshot']['links'][0]['sr_ids'], self.ids[:2])
            self.assertEqual(report['snapshot']['items'][2]['document_note'], '해당 없음')
            res = await self.http.get(f'/{KEY}/reports/PLAN/1/hwpx')
            with ZipFile(BytesIO(res.content)) as archive:
                xml = archive.read('Contents/section0.xml').decode()
            for output in (str(report['pages']), xml):
                self.assertNotIn('작업계획서 ·', output)
                self.assertNotIn(title, output)
                self.assertNotIn('해당 없음', output)
                self.assertIn('보관 기간 설정 변경', output)
                self.assertNotIn('SR-0', output)

    async def test_linked_work_result_editor_images_in_preview_and_exports(self):
        from PIL import Image

        await self.setup_round()
        await self.send('reports', kind='PLAN', action='confirm')
        _, result = await self.make_work_documents()
        await self.send('links', kind='RESULT', entry_id=result, sr_ids=[self.ids[0]])
        await self.send('reports', kind='RESULT', action='draft')

        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch('app.services.work_documents.UPLOAD_ROOT', root))
        before, after = [f'/api/uploads/pm/{uuid4().hex}.png' for _ in range(2)]
        legacy = '/api/uploads/work_documents/images/example.jpg'
        for src, color in [(before, 'red'), (after, 'green'), (legacy, 'blue')]:
            file = root / src.removeprefix('/api/uploads/')
            file.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (24, 10), color).save(file)

        await M.get_form_entries_collection().update_one({'_id': ObjectId(result)}, {'$set': {
            'data.작업 결과': [
                {'작업 전': f'변경 전 화면\n\n![사진](<{before}>)', '작업 전__format': 'markdown',
                 '작업 후': f'![image.png]({after})', '작업 후__format': 'markdown',
                 '작업 전 사진': [], '작업 후 사진': []},
                {'작업 전': f'![작업 전 사진](<{legacy}>)', '작업 전 사진': [before],
                 '작업 후': f'![외부](https://example.org{before})',
                 '작업 후 사진': ['/api/uploads/pm/../test.png', after.replace('.png', '.pdf')]},
            ]}})
        report = (await self.http.get('/' + KEY)).json()['reports'][-1]
        self.assertTrue(report['stale'])
        await self.send('reports', kind='RESULT', action='refresh')
        report = (await self.http.get('/' + KEY)).json()['reports'][-1]
        tables = [block for page in report['pages'] for block in page if block.get('style') == 'comparison']
        self.assertEqual([t['images'] for t in tables if t.get('images')],
                         [{'1': {'0': [before, legacy], '1': [after]}}])
        url = f'/{KEY}/reports/RESULT/1/'
        md = (await self.http.get(url + 'md')).text
        self.assertIn('변경 전 화면<br>![작업 전]', md)
        self.assertEqual(md.count('![작업 전]'), 2)
        self.assertEqual(md.count('![작업 후]'), 1)
        self.assertEqual(md.count('data:image/png;base64,'), 3)
        self.assertNotIn('/api/uploads/', md)
        hwpx = await self.http.get(url + 'hwpx')
        with ZipFile(BytesIO(hwpx.content)) as archive:
            self.assertEqual(archive.read('Contents/section0.xml').count(b'<hp:pic '), 3)
        key = 'before' + self.ids[0]
        await self.send('reports', kind='RESULT', action='save', excluded_images={key: [before, before]})
        detail = (await self.http.get('/' + KEY)).json()
        draft = detail['reports'][-1]
        self.assertFalse(draft['stale'])
        self.assertEqual(draft['excluded_images'], {key: [before]})
        self.assertEqual(detail['history'][-1]['changes'], ['SR-0 · 작업 전 이미지'])
        self.assertNotIn(before, str(detail['history']))
        self.assertEqual(draft['snapshot']['links'][0]['report_data']['before_images'], [before, legacy])
        self.assertNotIn(before, str(draft['pages']))
        self.assertIn(legacy, str(draft['pages']))
        md = (await self.http.get(url + 'md')).text
        self.assertEqual(md.count('![작업 전]'), 1)
        self.assertEqual(md.count('data:image/png;base64,'), 2)
        hwpx = await self.http.get(url + 'hwpx')
        with ZipFile(BytesIO(hwpx.content)) as archive:
            self.assertEqual(archive.read('Contents/section0.xml').count(b'<hp:pic '), 2)
        self.user.permissions.remove('job')
        await self.send('reports', code=403, kind='RESULT', action='save', excluded_images={key: []})
        await self.send('reports', kind='RESULT', action='save', notes={key: '본문 수정'})
        redacted = (await self.http.get('/' + KEY)).text
        for src in (before, after, legacy):
            self.assertNotIn(src, redacted)
        self.assertNotIn('excluded_images', redacted)
        self.user.permissions.append('job')
        self.assertEqual((await d.get(KEY))['reports'][-1]['excluded_images'], {key: [before]})

    async def test_result_image_exclusions_are_scoped_and_survive_refresh_and_revision(self):
        await self.setup_round()
        sid, other = self.ids[:2]
        key = 'before' + sid
        shared, removed, added, manual = [f'/api/uploads/pm/{uuid4().hex}.png' for _ in range(4)]
        await self.send('reports', code=422, kind='PLAN', action='save', excluded_images={key: [shared]})
        await self.send('reports', kind='PLAN', action='confirm')
        _, entry = await self.make_work_documents()
        collection = M.get_form_entries_collection()
        await collection.update_one({'_id': ObjectId(entry)}, {'$set': {
            'data.작업 결과': [{'작업 전 사진': [shared, removed], '작업 후 사진': [shared]}]}})
        await self.send('links', kind='RESULT', entry_id=entry, sr_ids=[sid, other])
        await self.send('reports', kind='RESULT', action='draft')
        for invalid in ({'before' + self.ids[2]: [shared]}, {'after' + sid: [removed]}, {key: [manual]}):
            await self.send('reports', code=422, kind='RESULT', action='save', excluded_images=invalid)
        await self.send('reports', kind='RESULT', action='save', notes={key: f'추가 ![]({manual})'},
                        excluded_images={key: [shared, removed]})
        draft = (await self.http.get('/' + KEY)).json()['reports'][-1]
        self.assertIn(manual, str(draft['pages']))
        tables = [block for page in draft['pages'] for block in page if block.get('style') == 'comparison']
        self.assertEqual(tables[0]['images'], {'1': {'1': [shared]}})
        self.assertEqual(tables[1]['images'], {'1': {'0': [shared, removed], '1': [shared]}})
        await collection.update_one({'_id': ObjectId(entry)}, {'$set': {
            'data.작업 결과.0.작업 전 사진': [added, shared]}})
        await self.send('reports', kind='RESULT', action='refresh')
        await self.send('reports', kind='RESULT', action='confirm')
        await self.send('reports', kind='RESULT', action='draft', reason='사진 복원')
        reports = (await self.http.get('/' + KEY)).json()['reports']
        for report in reports[-2:]:
            self.assertEqual(report['excluded_images'], {key: [shared]})
            first = next(b for p in report['pages'] for b in p if b.get('style') == 'comparison')
            self.assertEqual(first['images']['1']['0'], [added])
        await self.send('reports', kind='RESULT', action='save', excluded_images={key: []})
        final, revision = (await self.http.get('/' + KEY)).json()['reports'][-2:]
        self.assertEqual(final, reports[-2])
        self.assertFalse(revision.get('excluded_images'))
        first = next(b for p in revision['pages'] for b in p if b.get('style') == 'comparison')
        self.assertEqual(first['images']['1']['0'], [added, shared])
        self.assertIn(manual, str(first))

    async def test_service_report_export_and_redaction(self):
        await self.setup_round()
        plan, result = await self.make_work_documents()
        sid = self.ids[0]
        other = self.ids[2]
        await d.requests().update_one({'_id': ObjectId(other)}, {'$set': {'related_system': '통계 포털'}})
        await d.requests().update_one({'_id': ObjectId(sid)}, {'$set': {
            'related_system': '통계 포털', 'request_type': 'BUG_FIX', 'impact_scope': 'EXTERNAL_USERS',
            'reviewer_name': '검토 담당'}})
        await M.get_form_entries_collection().update_one({'_id': ObjectId(plan)}, {'$set': {
            'data.개발 내용': [{'세부 작업 내용': '계획 세부 근거'}],
            'data.작업자 정보': [{'성함/직책': '작업자 갑', '회사명': '운영', '연락처': '비공개전화'}]}})
        await self.send('links', kind='PLAN', entry_id=plan, sr_ids=[sid])
        await self.send('reports', kind='PLAN', action='refresh', notes={'category'+sid: '대외 서비스', 'purpose': '목적 변경 시도'})
        await self.send('reports', kind='PLAN', action='confirm')
        await M.get_form_entries_collection().update_one({'_id': ObjectId(result)}, {'$set': {
            'data.작업 결과': [{'작업 전': '수정 전 증빙', '작업 후': '수정 후 증빙',
                             '작업 전 사진': ['/api/uploads/form_entries/test.png'],
                             '작업 후 사진': ['https://example.org/skip.png']}]}})
        await self.send('links', kind='RESULT', entry_id=result, sr_ids=[sid], plan_id=plan)
        _, second = await self.make_work_documents()
        await M.get_form_entries_collection().update_one({'_id': ObjectId(second)}, {'$set': {
            'data.작업 결과': [{'작업 후': '두 번째 증빙', '작업 후 사진': ['/api/uploads/form_entries/second.png']}]}})
        await self.send('links', kind='RESULT', entry_id=second, sr_ids=[other])
        await self.send('reports', kind='RESULT', action='draft', notes={'purpose': '목적 변경 시도'})
        await M.get_form_entries_collection().delete_many({})
        from PIL import Image
        buf = BytesIO()
        Image.new('RGB', (24, 10), 'white').save(buf, format='PNG')
        image = self.enterContext(patch('app.services.work_documents.local_image', return_value=buf.getvalue()))
        for kind, expected in [('PLAN', ['개요', '계획 세부 근거', '(운영) 작업자 갑', '담당자별 역할',
                                         '총괄 담당자', '차효성(데이터운영팀장)',
                                         '서비스 배포 상세', '작업 요인별 우선순위', '서비스 기능별 우선순위']),
                               ('RESULT', ['담당자 확인', '검토 담당', '확인 결과', '서명', '서비스별 배포 결과',
                                           '수정 전 증빙', '수정 후 증빙', '(목적)', '(일시)', '(대상)', '19:00', '20:30'])]:
            url = f'/{KEY}/reports/{kind}/1/hwpx'
            self.user.permissions = ['sr', 'sr_manager', 'job']
            res = await self.http.get(url)
            self.assertEqual(res.status_code, 200, res.text[:100] if res.status_code != 200 else '')
            with ZipFile(BytesIO(res.content)) as archive:
                xml = archive.read('Contents/section0.xml').decode()
                if kind == 'RESULT':
                    from xml.etree import ElementTree as ET
                    tables = ET.fromstring(xml).findall('.//{*}tbl')
                    comparison = next(t for t in tables if any(
                        node.text == '작업 전 (없을 경우 생략)' for node in t.findall('.//{*}t')))
                    header, body, second_row = comparison.findall('{*}tr')
                    self.assertEqual([t.text for t in header.findall('.//{*}t') if t.text],
                                     ['작업 전 (없을 경우 생략)', '작업 후'])
                    before, after = body.findall('{*}tc')
                    self.assertEqual([t.text for t in before.findall('.//{*}t') if t.text], ['- 수정 전 증빙'])
                    self.assertEqual([t.text for t in after.findall('.//{*}t') if t.text],
                                     ['- 수정 후 증빙'])
                    self.assertIsNotNone(before.find('.//{*}pic'))
                    self.assertIsNone(after.find('.//{*}pic'))
                    other_before, other_after = second_row.findall('{*}tc')
                    self.assertIsNone(other_before.find('.//{*}pic'))
                    self.assertIsNotNone(other_after.find('.//{*}pic'))
                    self.assertIn('- 두 번째 증빙', [t.text for t in other_after.findall('.//{*}t')])
                    self.assertNotIn('작업결과서 ·', xml)
                    self.assertNotIn('SR-0', xml)
                    self.assertNotIn('대응 계획', xml)
                    self.assertNotIn('작업계획서(서비스외) 테스트', xml)
                    self.assertTrue(any(path.startswith('BinData/') for path in archive.namelist()))
                    self.assertIn('hp:pic', xml)
                    self.assertIn('1판 초안', xml)
                for text in [*expected, *PURPOSE[kind].splitlines(), '통계 포털', '대외 서비스', '(버그) 작업 0']:
                    self.assertIn(text, xml)
                self.assertNotIn('목적 변경 시도', xml)
                self.assertNotIn('배포 절차 및 영향', xml)
                self.assertNotIn('비공개전화', xml)
                self.assertIn('pageBreak="1"', xml)
            md_url = url.removesuffix('hwpx') + 'md'
            md = (await self.http.get(md_url)).text
            for text in expected:
                self.assertIn(text, md)
            if kind == 'RESULT':
                self.assertIn('| 작업 전 (없을 경우 생략) | 작업 후 |', md)
                self.assertIn(' | - 수정 후 증빙 |', md)
                self.assertIn('| - 수정 전 증빙<br>![작업 전]', md)
                self.assertIn('- 두 번째 증빙<br>![작업 후]', md)
                self.assertIn('data:image/png;base64,', md)
                self.assertNotIn('작업결과서 ·', md)
                self.assertNotIn('SR-0', md)
            self.assertNotIn('비공개전화', md)
            self.user.permissions.remove('job')
            filtered = (await self.http.get(md_url)).text
            self.assertIn('통계 포털', filtered)
            for private in ['증빙', '계획 세부 근거', '작업자 갑', 'data:image/', '작업결과서 ·']:
                self.assertNotIn(private, filtered)
            redacted = await self.http.get(url)
            with ZipFile(BytesIO(redacted.content)) as archive:
                xml = archive.read('Contents/section0.xml').decode()
                self.assertNotIn('hp:pic', xml)
                self.assertIn('통계 포털', xml)
                for private in ['증빙', '계획 세부 근거', '작업자 갑']:
                    self.assertNotIn(private, xml)
        self.assertEqual([call.args[0] for call in image.call_args_list],
                         ['/api/uploads/form_entries/test.png', '/api/uploads/form_entries/second.png'] * 2)
        self.assertEqual((await self.http.get(f'/{KEY}/reports/PLAN/2/hwpx')).status_code, 404)
        self.assertEqual((await self.http.get(f'/{KEY}/reports/PLAN/1/hwpx?version=1')).status_code, 409)
