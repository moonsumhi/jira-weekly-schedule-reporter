"""Asset-backed recurring inspection targets, with isolated disposable MongoDB collections."""
from base64 import b64encode
from copy import deepcopy
from io import BytesIO
import os
import unittest
from unittest.mock import patch

from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.db.mongo import MongoClientManager as M
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.routers.asset_work_history import router as history_router
from app.routers.health_actions import router as action_router
from app.routers.inspection_resources import router, SETTING, RESOURCE_MAPPINGS, RESOURCE_HOST_ALIASES
from app.routers.monthly_inspection_reports import Preview
from app.services import monthly_inspection_reports as reports
from test_monthly_inspection_reports import PrefixDB


@unittest.skipUnless(os.environ.get('INSPECTION_TEST_MONGO') == '1', 'Explicit disposable MongoDB tests only')
class ResourceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        M._client = None
        self.db = PrefixDB(M.get_db())
        self.db_patch = patch.object(M, 'get_db', return_value=self.db)
        self.db_patch.start()
        self.aid, self.bid, self.sid = [ObjectId() for _ in range(3)]
        self.user = UserPublic(id=str(ObjectId()), email='resource-test@example.com', full_name='점검자', permissions=['server_check'])
        await M.get_assets_servers_collection().insert_many([
            {'_id': self.aid, 'name': 'WEB-01', 'ip': '192.0.2.1'},
            {'_id': self.bid, 'name': 'DB-01', 'ip': '192.0.2.2'}])
        self.source = {'_id': self.sid, 'report_date': '2026-09-17', 'report_title': '9월 자원',
                       'summary': [{'host_name': 'web-01', 'ip': '192.0.2.1', 'cpu': '0%', 'ram': '82%', 'disk_max': '95%'}]}
        await M.get_db()[M.HEALTH_REPORTS].insert_one(deepcopy(self.source))
        app = FastAPI(); app.include_router(router, prefix='/resources')
        app.include_router(action_router, prefix='/health-reports')
        app.include_router(history_router, prefix='/assets')
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url='http://test')

    async def asyncTearDown(self):
        await self.client.aclose(); await self.db.cleanup(); self.db_patch.stop()
        M.get_client().close(); M._client = None

    async def save(self, ids=None, version=0):
        response = await self.client.put('/resources/targets', json={'version': version, 'asset_ids': ids if ids is not None else [str(self.aid)]})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def month(self, month='2026-09'):
        response = await self.client.get('/resources', params={'month': month})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_empty_targets_do_not_import_uploaded_servers(self):
        data = await self.month()
        self.assertEqual(data['items'], [])
        self.assertEqual(len(data['other_records']), 1)
        self.assertEqual((await self.client.get('/resources/targets')).json(), {'version': 0, 'assets': []})

    async def set_status(self, previous, status, **overrides):
        body = {'month': '2026-09', 'row_key': reports.resource_rows(self.source)[0]['key'],
                'previous': previous, 'status': status, **overrides}
        return await self.client.patch(f'/resources/{self.sid}/action-status', json=body)

    async def history(self, asset_id=None, **params):
        response = await self.client.get(f'/assets/{asset_id or self.aid}/work-history', params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def other_actions(self, source=None, action_id=None, status=200, row_key=None):
        source = source or self.source
        url = f"/resources/{source['_id']}/action-history"
        if action_id:
            url += f'/{action_id}/images'
        key = row_key or reports.resource_rows(source)[0]['key']
        response = await self.client.get(url, params={'row_key': key})
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    async def add_record(self, date, host, memo, resolved=True, images=None):
        source = deepcopy(self.source)
        source.update(_id=ObjectId(), report_date=date)
        source['summary'][0].update(host_name=host, disk_max='90%', ram='31%')
        await self.db[M.HEALTH_REPORTS].insert_one(source)
        action = {**reports.new_resource_action(str(source['_id']), host), 'memo': memo, 'is_resolved': resolved,
                  'actor': '점검자', 'images': images or [], 'updated_at': reports.now()}
        await self.db[M.HEALTH_ACTIONS].insert_one(action)
        return source, action

    async def test_other_actions_exclude_current_show_same_month_and_lazy_evidence(self):
        self.assertEqual(await self.other_actions(), [])
        image = 'data:image/png;base64,dGVzdA=='
        previous, action = await self.add_record('2026-08-15', 'Web-01.example.', '로그 압축', images=[image])
        _, pending = await self.add_record('2026-09-10', 'WEB-01', '경로 분리 중', False)
        _, unrelated = await self.add_record('2026-09-12', 'db-01', '다른 서버')
        await self.add_record('2026-09-14', 'web-01', '', None)
        items = await self.other_actions()
        self.assertEqual([a['id'] for a in items], [str(pending['_id']), str(action['_id'])])
        self.assertEqual(items[1]['problems'], ['디스크 90%'])
        self.assertEqual(items[1]['image_count'], 1)
        self.assertNotIn(image, str(items))
        self.assertEqual((await self.other_actions(action_id=action['_id']))['images'], [image])
        await self.other_actions(action_id=unrelated['_id'], status=404)
        await self.set_status('unregistered', 'resolved', memo='현재 조치')
        self.assertEqual(await self.other_actions(), items)
        self.assertEqual([i['memo'] for i in await self.other_actions(previous)], ['현재 조치', '경로 분리 중'])
        await self.db[M.HEALTH_REPORTS].delete_one({'_id': previous['_id']})
        self.assertEqual([i['memo'] for i in await self.other_actions()], ['경로 분리 중'])
        await self.other_actions(row_key='unknown', status=404)
        self.user.permissions = ['asset']
        await self.other_actions(status=403)
        await self.other_actions(action_id=pending['_id'], status=403)

    async def test_other_actions_follow_manual_asset_and_exclude_ambiguous_rows(self):
        await self.add_record('2026-08-15', 'db-01', '대상 디스크 정리')
        self.assertEqual(await self.other_actions(), [])
        response = await self.client.put(f'/resources/{self.sid}/mappings', json={
            'month': '2026-09', 'row_key': reports.resource_rows(self.source)[0]['key'], 'asset_id': str(self.bid)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([i['memo'] for i in await self.other_actions()], ['대상 디스크 정리'])
        await self.db[M.HEALTH_REPORTS].update_one({'_id': self.sid}, {'$push': {
            'summary': {'host_name': 'web-01.', 'ip': '192.0.2.3'}}})
        await self.other_actions(status=409)

    async def test_unlinked_action_history_requires_exact_hostname_and_unique_source(self):
        await M.get_assets_servers_collection().delete_one({'_id': self.aid})
        await self.add_record('2026-07-01', 'web-01.example', '동일 단축명')
        await self.add_record('2026-07-02', 'another-host', '동일 IP')
        await self.add_record('2026-07-03', 'WEB-01.', '동일 호스트')
        duplicate, _ = await self.add_record('2026-07-04', 'web-01', '대상 불명')
        await self.db[M.HEALTH_REPORTS].update_one({'_id': duplicate['_id']}, {
            '$push': {'summary': {'host_name': 'WEB-01', 'ip': '192.0.2.8'}}})
        self.assertEqual([i['memo'] for i in await self.other_actions()], ['동일 호스트'])

    async def test_history_shows_only_saved_actions_with_the_original_problem(self):
        self.user.permissions.append('asset')
        await self.db[M.HEALTH_REPORTS].update_one({'_id': self.sid}, {'$set': {
            'summary.0.action_items': '로그 정리 필요', 'summary.0.log_errors': '백업 실패',
            'servers': [{'host_name': 'Web-01.', 'ip': '192.0.2.1',
                         'disks': [{'filesystem': '/var/log', 'pct': '90%'}],
                         'overall_comment': '관련 없는 점검 의견'}]}})
        self.assertEqual((await self.history())['total'], 0)
        self.assertEqual((await self.set_status('unregistered', 'pending')).status_code, 204)
        pending = (await self.history())['items'][0]
        self.assertEqual(pending['type'], 'resource_action')
        self.assertIs(pending['is_resolved'], False)
        self.assertEqual((await self.set_status('pending', 'resolved', memo='로그 압축')).status_code, 204)
        later = deepcopy(self.source)
        later.update(_id=ObjectId(), report_date='2026-10-19')
        later['summary'][0].update(ram='50%', disk_max='45%')
        await self.db[M.HEALTH_REPORTS].insert_one(later)
        history = await self.history()
        self.assertEqual(history['total'], 1)
        item = history['items'][0]
        self.assertEqual(item['id'], pending['id'])
        self.assertEqual(item['report_date'], '2026-09-17')
        self.assertEqual(item['problems'], ['RAM 82%', '디스크 90% (/var/log)', '로그 · 백업 실패', '로그 정리 필요'])
        self.assertEqual((item['memo'], item['actor'], item['is_resolved']), ('로그 압축', '점검자', True))
        for key in ('cpu', 'ram', 'disk', 'detail', 'actor_email', 'images'):
            self.assertNotIn(key, item)
        self.assertEqual((await self.history(self.bid))['total'], 0)
        detail_url = f"/assets/{self.aid}/resource-actions/{item['id']}"
        detail = (await self.client.get(detail_url)).json()
        self.assertEqual(detail['source_id'], str(self.sid))
        self.assertEqual(detail['report_date'], '2026-09-17')
        self.assertEqual(detail['record']['disk']['value'], 90)
        self.assertEqual(detail['record']['action']['id'], item['id'])
        self.assertEqual(detail['record']['action']['memo'], '로그 압축')
        self.assertNotIn('actor_email', detail['record']['action'])
        await self.client.delete(f'/health-reports/{self.sid}/actions/Web-01.')
        self.assertEqual((await self.history())['total'], 0)
        self.assertEqual((await self.client.get(detail_url)).status_code, 404)

    async def test_action_detail_is_scoped_to_the_selected_upload_and_matches_the_resource_dialog(self):
        self.user.permissions.append('asset')
        for month, value in [('08', '81%'), ('09', '97%')]:
            other = deepcopy(self.source)
            other.update(_id=ObjectId(), report_date=f'2026-{month}-20')
            other['summary'][0]['disk_max'] = value
            await self.db[M.HEALTH_REPORTS].insert_one(other)
            await self.client.post(f"/health-reports/{other['_id']}/actions/web-01", json={'memo': '다른 점검 기록'})
        res = await self.client.post(f'/health-reports/{self.sid}/actions/WEB-01.',
                                     json={'memo': '선택한 조치', 'is_resolved': False})
        url = f"/assets/{self.aid}/resource-actions/{res.json()['id']}"
        detail = (await self.client.get(url)).json()
        self.assertEqual(detail['source_id'], str(self.sid))
        self.assertEqual(detail['record']['disk']['delta'], 14)
        self.assertEqual(detail['record']['action']['host_name'], 'WEB-01.')
        self.assertEqual(detail['record']['action']['memo'], '선택한 조치')
        original = (await self.client.get('/resources', params={'month': '2026-09', 'source_id': str(self.sid)})).json()
        for key in ('disk', 'cpu', 'ram', 'detail', 'asset', 'findings', 'key'):
            self.assertEqual(detail['record'][key], original['records'][0][key])
        await self.db[M.HEALTH_REPORTS].delete_one({'_id': self.sid})
        self.assertEqual((await self.client.get(url)).status_code, 404)

    async def test_history_and_evidence_require_asset_and_inspection_access_and_follow_relink(self):
        self.user.permissions.append('asset')
        img = 'data:image/png;base64,ZXhhbXBsZQ=='
        await self.client.post(f'/health-reports/{self.sid}/actions/web-01',
                               json={'is_resolved': False, 'memo': '분석 중', 'images': [img]})
        item = (await self.history())['items'][0]
        self.assertEqual(item['image_count'], 1)
        self.assertNotIn(img, str(item))
        path = f"/resource-actions/{item['id']}/images"
        url = f'/assets/{self.aid}' + path
        detail_url = url.removesuffix('/images')
        self.assertEqual((await self.client.get(url)).json(), {'images': [img]})
        self.assertEqual((await self.client.get(detail_url)).json()['record']['action']['images'], [img])
        self.user.permissions = ['asset']
        self.assertEqual(await self.history(), {'total': 0, 'items': []})
        self.assertEqual((await self.client.get(url)).status_code, 403)
        self.assertEqual((await self.client.get(detail_url)).status_code, 403)
        self.user.permissions = ['server_check']
        self.assertEqual((await self.client.get(url)).status_code, 403)
        self.assertEqual((await self.client.get(detail_url)).status_code, 403)
        self.user.permissions.append('asset')
        mapped = await self.client.put(f'/resources/{self.sid}/mappings', json={
            'month': '2026-09', 'row_key': reports.resource_rows(self.source)[0]['key'], 'asset_id': str(self.bid)})
        self.assertEqual(mapped.status_code, 200, mapped.text)
        self.assertEqual((await self.history())['total'], 0)
        self.assertEqual((await self.client.get(url)).status_code, 404)
        self.assertEqual((await self.client.get(detail_url)).status_code, 404)
        linked = (await self.client.get(f'/assets/{self.bid}' + path.removesuffix('/images'))).json()['record']
        self.assertEqual(linked['asset']['id'], str(self.bid))
        self.assertEqual(linked['mapping_state'], 'manual')
        self.assertEqual((await self.history(self.bid))['items'], [item])
        self.assertEqual((await self.client.get(f'/assets/{self.bid}' + path)).json(), {'images': [img]})
        await self.db[RESOURCE_HOST_ALIASES].delete_many({})
        self.assertEqual((await self.history(self.bid))['items'], [item])
        self.assertEqual((await self.history())['total'], 0)

    async def test_action_with_no_recorded_problem_does_not_show_healthy_measurements_or_placeholders(self):
        self.user.permissions.append('asset')
        await self.db[M.HEALTH_REPORTS].update_one({'_id': self.sid}, {'$set': {
            'summary.0.ram': '45%', 'summary.0.disk_max': '32%', 'summary.0.log_errors': '특이사항 없음',
            'summary.0.action_items': '해당 없음'}})
        await self.set_status('unregistered', 'resolved', memo='인증서 교체')
        item = (await self.history())['items'][0]
        self.assertEqual(item['problems'], [])
        self.assertEqual(item['memo'], '인증서 교체')

    async def test_history_respects_approved_aliases_and_rejects_ambiguous_and_orphan_actions(self):
        self.user.permissions.append('asset')
        await self.client.put(f'/resources/{self.sid}/mappings', json={
            'month': '2026-09', 'row_key': reports.resource_rows(self.source)[0]['key'], 'asset_id': str(self.bid)})
        later = deepcopy(self.source)
        later.update(_id=ObjectId(), report_date='2026-10-19')
        later['summary'][0]['host_name'] = 'WEB-01.test'
        await self.db[M.HEALTH_REPORTS].insert_one(later)
        await self.client.post(f"/health-reports/{later['_id']}/actions/web-01.test", json={'memo': '백업 완료'})
        self.assertEqual((await self.history(self.bid))['total'], 1)
        self.assertEqual((await self.history())['total'], 0)
        await self.db[M.HEALTH_REPORTS].update_one({'_id': later['_id']}, {'$push': {
            'summary': {'host_name': 'web-01.test.', 'ip': '192.0.2.3'}}})
        self.assertEqual((await self.history(self.bid))['total'], 0)
        self.assertEqual((await self.history())['total'], 0)
        await self.db[M.HEALTH_REPORTS].delete_one({'_id': later['_id']})
        self.assertEqual((await self.history(self.bid))['total'], 0)

    async def test_action_in_combined_pagination_and_reset_to_unregistered(self):
        self.user.permissions.append('asset')
        await self.set_status('unregistered', 'pending')
        await self.db[M.ASSET_NOTES].insert_one({
            'asset_id': str(self.aid), 'content': '메모', 'occurred_on': '2025-01-01', 'version': 1,
            'created_by_id': self.user.id, 'created_by': '작성자', 'updated_by': '작성자',
            'created_at': reports.now().replace(year=2025, month=1), 'updated_at': reports.now()})
        first, second = await self.history(limit=1), await self.history(limit=1, offset=1)
        self.assertEqual((first['total'], second['total']), (2, 2))
        self.assertEqual([page['items'][0]['type'] for page in (first, second)], ['resource_action', 'note'])
        await self.set_status('pending', 'unregistered')
        self.assertEqual((await self.history())['total'], 1)
        await self.set_status('unregistered', 'resolved', memo='저장한 기록')
        await self.set_status('resolved', 'unregistered')
        self.assertEqual((await self.history())['items'][0]['memo'], '저장한 기록')

    async def test_inline_action_status_preserves_notes_and_evidence(self):
        self.assertEqual((await self.set_status('unregistered', 'pending')).status_code, 204)
        col = self.db[M.HEALTH_ACTIONS]
        action = await col.find_one({'report_id': str(self.sid)})
        self.assertIs(action['is_resolved'], False)
        evidence = {'memo': '정리 전 확인', 'images': ['data:image/png;base64,ZXhhbXBsZQ==']}
        await col.update_one({'_id': action['_id']}, {'$set': evidence})
        memo = evidence['memo']
        for previous, status, expected in [('pending', 'resolved', True), ('resolved', 'unregistered', None),
                                           ('unregistered', 'resolved', True)]:
            fields = {}
            if status == 'resolved':
                fields['previous_memo'] = memo
                memo += '\n로그 정리 후 사용량 확인'
                fields['memo'] = '  ' + memo + '  '
            response = await self.set_status(previous, status, **fields)
            self.assertEqual(response.status_code, 204, response.text)
            row = (await self.month())['records'][0]
            self.assertEqual(row['action']['id'], str(action['_id']))
            self.assertIs(row['action']['is_resolved'], expected)
            self.assertEqual(row['action']['images'], [])
            detail = (await self.client.get(f'/health-reports/{self.sid}/actions')).json()
            self.assertEqual(len(detail), 1)
            self.assertIs(detail[0]['is_resolved'], expected)
            self.assertEqual(detail[0]['memo'], memo)
            self.assertEqual(detail[0]['images'], evidence['images'])
        self.assertEqual((await self.set_status('pending', 'unregistered')).status_code, 409)
        self.assertIs((await col.find_one({'_id': action['_id']}))['is_resolved'], True)

    async def test_inline_completion_adds_evidence_to_detail_report_and_asset_history(self):
        from PIL import Image

        self.user.permissions.append('asset')
        images = []
        for fmt in ('PNG', 'JPEG', 'WEBP', 'GIF'):
            buffer = BytesIO()
            Image.new('RGB', (10, 12), 'blue').save(buffer, format=fmt)
            images.append(f'data:image/{fmt.lower()};base64,' + b64encode(buffer.getvalue()).decode())

        response = await self.set_status('unregistered', 'resolved', memo='로그 압축', additional_images=images[:2])
        self.assertEqual(response.status_code, 204, response.text)
        url = f'/health-reports/{self.sid}/actions'
        first = (await self.client.get(url)).json()[0]
        self.assertEqual(first['images'], images[:2])
        self.assertEqual((await self.set_status('resolved', 'pending')).status_code, 204)
        response = await self.set_status('pending', 'resolved', memo='재점검 완료',
                                         previous_memo='로그 압축', additional_images=images[2:])
        self.assertEqual(response.status_code, 204, response.text)
        action = (await self.client.get(url)).json()[0]
        self.assertEqual((action['id'], action['memo'], action['images']), (first['id'], '재점검 완료', images))
        self.assertEqual((await self.month())['records'][0]['action']['images'], [])
        rows, _ = await reports.resource_snapshot(self.source)
        self.assertEqual(rows[0]['action']['images'], images)
        item = (await self.history())['items'][0]
        self.assertEqual(item['image_count'], len(images))
        detail = await self.client.get(f"/assets/{self.aid}/resource-actions/{item['id']}")
        self.assertEqual(detail.json()['record']['action']['images'], images)

    async def test_invalid_evidence_does_not_change_action_or_memo(self):
        for image in ('https://example.org/test.png', 'data:image/svg+xml;base64,AA==',
                      'data:image/png;base64,broken', 'data:image/png;base64,AAAA',
                      'data:image/jpeg;base64,' + 'A' * (4 * 1024 * 1024 + 4)):
            response = await self.set_status('unregistered', 'resolved', memo='로그 정리', additional_images=[image])
            self.assertEqual(response.status_code, 422)
        response = await self.set_status('unregistered', 'pending', additional_images=['invalid'])
        self.assertEqual(response.status_code, 422)
        self.assertEqual(await self.db[M.HEALTH_ACTIONS].count_documents({}), 0)

    async def test_completion_requires_a_description_before_creating_an_action(self):
        for fields in ({}, {'memo': ''}, {'memo': ' \n\t '}, {'memo': 'x' * 10001}):
            response = await self.set_status('unregistered', 'resolved', **fields)
            self.assertEqual(response.status_code, 422)
        response = await self.client.post(f'/health-reports/{self.sid}/actions/web-01',
                                          json={'is_resolved': True, 'memo': '  '})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(await self.db[M.HEALTH_ACTIONS].count_documents({}), 0)
        response = await self.set_status('unregistered', 'resolved', memo='  로그 정리 완료  ')
        self.assertEqual(response.status_code, 204)
        action = (await self.month())['records'][0]['action']
        self.assertIs(action['is_resolved'], True)
        self.assertEqual(action['memo'], '로그 정리 완료')

    async def test_completion_does_not_overwrite_a_concurrent_memo_edit(self):
        self.assertEqual((await self.set_status('unregistered', 'pending')).status_code, 204)
        col = self.db[M.HEALTH_ACTIONS]
        await col.update_one({'report_id': str(self.sid)}, {'$set': {'memo': '다른 사용자의 진행 기록'}})
        response = await self.set_status('pending', 'resolved', previous_memo='', memo='로그 정리')
        self.assertEqual(response.status_code, 409)
        action = (await self.month())['records'][0]['action']
        self.assertIs(action['is_resolved'], False)
        self.assertEqual(action['memo'], '다른 사용자의 진행 기록')

    async def test_inline_action_rejects_wrong_row_or_insufficient_access(self):
        self.user.is_internal = False
        self.assertEqual((await self.set_status('unregistered', 'pending')).status_code, 403)
        self.user.is_internal = True
        self.user.permissions = []
        self.assertEqual((await self.set_status('unregistered', 'pending')).status_code, 403)
        self.user.permissions = ['server_check']
        self.assertEqual((await self.set_status('unregistered', 'unknown')).status_code, 422)
        self.assertEqual((await self.set_status('unregistered', 'pending', month='2026-10')).status_code, 422)
        self.assertEqual((await self.set_status('unregistered', 'pending', row_key='stale')).status_code, 409)
        await self.db[M.HEALTH_REPORTS].update_one(
            {'_id': self.sid}, {'$push': {'summary': {'host_name': 'WEB-01.', 'ip': '192.0.2.3'}}})
        self.assertEqual((await self.set_status('unregistered', 'pending')).status_code, 409)
        self.assertEqual(await self.db[M.HEALTH_ACTIONS].count_documents({}), 0)

    async def test_targets_are_live_asset_references_and_survive_missing_month(self):
        await self.save([str(self.aid), str(self.bid)])
        config = await M.get_db()[M.APP_SETTINGS].find_one({'_id': SETTING})
        self.assertNotIn('assets', config)
        data = await self.month()
        self.assertEqual(data['items'][0]['records'][0]['cpu']['value'], 0)
        self.assertEqual(data['items'][0]['records'][0]['mapping_state'], 'automatic')
        self.assertEqual(data['items'][1]['records'], [])
        await M.get_assets_servers_collection().update_one({'_id': self.bid}, {'$set': {'name': 'DB-RENAMED', 'ip': '192.0.2.22'}})
        data = await self.month('2026-10')
        self.assertIsNone(data['source'])
        self.assertEqual(len(data['items']), 2)
        self.assertTrue(all(not i['records'] for i in data['items']))
        self.assertEqual(data['items'][1]['asset']['name'], 'DB-RENAMED')
        self.assertEqual(data['items'][1]['asset']['ip'], '192.0.2.22')

    async def test_target_save_detects_concurrent_changes(self):
        await self.save()
        for version in (0, 2):
            response = await self.client.put('/resources/targets', json={'version': version, 'asset_ids': []})
            self.assertEqual(response.status_code, 409)
        await self.save([str(self.bid)], 1)
        response = await self.client.put('/resources/targets', json={'version': 1, 'asset_ids': []})
        self.assertEqual(response.status_code, 409)
        self.assertEqual((await self.month())['items'][0]['asset']['id'], str(self.bid))

    async def test_rejects_duplicate_missing_deleted_targets(self):
        await M.get_assets_servers_collection().update_one({'_id': self.bid}, {'$set': {'is_deleted': True}})
        for ids in ([str(self.aid), str(self.aid)], [str(ObjectId())], [str(self.bid)]):
            response = await self.client.put('/resources/targets', json={'version': 0, 'asset_ids': ids})
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual((await self.month())['version'], 0)

    async def test_target_removal_preserves_sources_and_frozen_reports(self):
        await self.save()
        row = (await self.month())['records'][0]
        frozen = {'_id': ObjectId(), 'state': 'FINAL', 'snapshot': {'servers': [row]}}
        await M.get_db()[reports.REPORTS].insert_one(deepcopy(frozen))
        await self.save([], 1)
        self.assertEqual((await self.month())['items'], [])
        self.assertEqual((await self.month())['other_records'][0]['asset']['id'], str(self.aid))
        self.assertEqual(await M.get_db()[M.HEALTH_REPORTS].find_one({'_id': self.sid}), self.source)
        self.assertEqual(await M.get_db()[reports.REPORTS].find_one({'_id': frozen['_id']}), frozen)
        self.assertEqual(await M.get_db()[reports.MAPPINGS].count_documents({}), 0)

    async def test_asset_hostname_fix_is_shared_with_reports_and_next_month(self):
        await self.save()
        await M.get_assets_servers_collection().update_one({'_id': self.aid}, {'$set': {'name': 'outdated'}})
        data = await self.month()
        self.assertEqual(data['items'][0]['records'], [])
        self.assertEqual(data['other_records'][0]['candidate']['id'], str(self.aid))
        self.assertEqual(data['other_records'][0]['mapping_issue'], 'hostname_mismatch')
        await M.get_assets_servers_collection().update_one({'_id': self.aid}, {'$set': {'name': 'WEB-01'}})
        october = deepcopy(self.source); october.update(_id=ObjectId(), report_date='2026-10-15')
        await M.get_db()[M.HEALTH_REPORTS].insert_one(october)
        for month in ('2026-09', '2026-10'):
            data = await self.month(month)
            self.assertEqual(data['items'][0]['records'][0]['asset']['id'], str(self.aid))
            _, snapshot = await reports.snapshot(Preview(month=month))
            self.assertEqual(snapshot['servers'][0]['asset']['id'], str(self.aid))
        self.assertEqual(await M.get_db()[reports.MAPPINGS].count_documents({}), 0)

    async def test_reports_share_automatic_target_matching(self):
        await self.save()
        _, snapshot = await reports.snapshot(Preview(month='2026-09'))
        self.assertEqual(snapshot['servers'][0]['asset']['id'], str(self.aid))
        self.assertEqual(snapshot['servers'][0]['mapping_state'], 'automatic')

    async def test_confirmed_resource_preview_mapping_persists_without_changing_inventory_or_targets(self):
        await self.save([str(self.aid), str(self.bid)])
        await M.get_assets_servers_collection().update_one({'_id': self.aid}, {'$set': {'name': 'old-host'}})
        data = await self.month()
        row = data['other_records'][0]
        body = {'month': '2026-09', 'source_id': str(self.sid), 'mappings': [{'row_key': row['key'], 'asset_id': str(self.bid)}]}
        response = await self.client.post('/resources/preview', json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['items'][1]['records'][0]['mapping_state'], 'manual')
        current = await self.month()
        self.assertEqual(current['records'][0]['mapping_state'], 'manual')
        self.assertEqual(current['records'][0]['asset']['id'], str(self.bid))
        self.assertEqual((await M.get_assets_servers_collection().find_one({'_id': self.aid}))['name'], 'old-host')
        self.assertEqual(await M.get_db()[M.HEALTH_REPORTS].find_one({'_id': self.sid}), self.source)
        self.assertEqual(await M.get_db()[RESOURCE_MAPPINGS].count_documents({'source_id': str(self.sid)}), 1)
        self.assertEqual(await M.get_db()[RESOURCE_HOST_ALIASES].count_documents({'short_hostname': 'web-01'}), 1)
        self.assertEqual(await M.get_db()[reports.MAPPINGS].count_documents({}), 0)
        self.assertEqual(await M.get_db()[reports.PREVIEWS].count_documents({}), 0)
        for override in ({'month': '2026-10'}, {'source_id': ''}, {'mappings': body['mappings'] * 2}):
            response = await self.client.post('/resources/preview', json={**body, **override})
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual((await self.client.put(f'/resources/{self.sid}/mappings', json=body)).status_code, 422)

    async def test_confirmed_mapping_survives_reload_and_reuses_hostname_for_future_upload(self):
        await self.save([str(self.aid), str(self.bid)])
        await M.get_assets_servers_collection().update_one({'_id': self.aid}, {'$set': {'name': 'renamed-inventory-host'}})
        first = await self.month()
        row = first['records'][0]
        self.assertIsNone(row['asset'])

        response = await self.client.put(f'/resources/{self.sid}/mappings', json={
            'month': '2026-09', 'row_key': row['key'], 'asset_id': str(self.aid),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['records'][0]['mapping_state'], 'manual')
        self.assertEqual(response.json()['records'][0]['asset']['id'], str(self.aid))

        # A fresh GET restores the saved selection without browser/session state.
        reloaded = await self.month()
        self.assertEqual(reloaded['records'][0]['asset']['id'], str(self.aid))
        self.assertEqual(await M.get_db()[RESOURCE_MAPPINGS].count_documents({'source_id': str(self.sid)}), 1)
        self.assertEqual(await M.get_db()[RESOURCE_HOST_ALIASES].count_documents({'short_hostname': 'web-01'}), 1)

        later = deepcopy(self.source)
        later.update(_id=ObjectId(), report_date='2026-10-15')
        later['summary'][0]['ip'] = '198.51.100.8'
        newly_registered = ObjectId()
        await M.get_assets_servers_collection().insert_one({
            '_id': newly_registered, 'name': 'web-01.ncdc.example', 'ip': '198.51.100.9',
        })
        await M.get_db()[M.HEALTH_REPORTS].insert_one(later)
        future = await self.month('2026-10')
        self.assertEqual(future['records'][0]['mapping_state'], 'manual')
        self.assertEqual(future['records'][0]['asset']['id'], str(self.aid))

    async def test_confirmed_hostname_alias_is_not_reused_when_current_source_is_ambiguous(self):
        await self.save([str(self.aid), str(self.bid)])
        await M.get_assets_servers_collection().update_one({'_id': self.aid}, {'$set': {'name': 'renamed-inventory-host'}})
        row = (await self.month())['records'][0]
        response = await self.client.put(f'/resources/{self.sid}/mappings', json={
            'month': '2026-09', 'row_key': row['key'], 'asset_id': str(self.aid),
        })
        self.assertEqual(response.status_code, 200, response.text)

        duplicate = deepcopy(self.source)
        duplicate.update(_id=ObjectId(), report_date='2026-10-15')
        duplicate['summary'].append({'host_name': 'web-01', 'ip': '192.0.2.9'})
        await M.get_db()[M.HEALTH_REPORTS].insert_one(duplicate)
        future = await self.month('2026-10')
        self.assertTrue(all(record['asset'] is None for record in future['records']))

    async def test_clearing_mapping_removes_source_alias(self):
        await self.save([str(self.aid)])
        await M.get_assets_servers_collection().update_one({'_id': self.aid}, {'$set': {'name': 'renamed-inventory-host'}})
        row = (await self.month())['records'][0]
        linked = await self.client.put(f'/resources/{self.sid}/mappings', json={
            'month': '2026-09', 'row_key': row['key'], 'asset_id': str(self.aid),
        })
        self.assertEqual(linked.status_code, 200, linked.text)
        cleared = await self.client.put(f'/resources/{self.sid}/mappings', json={
            'month': '2026-09', 'row_key': row['key'], 'asset_id': None,
        })
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertIsNone(cleared.json()['records'][0]['asset'])
        self.assertEqual(await M.get_db()[RESOURCE_MAPPINGS].count_documents({}), 0)
        self.assertEqual(await M.get_db()[RESOURCE_HOST_ALIASES].count_documents({}), 0)

    async def test_preview_can_connect_each_non_server_category(self):
        await M.get_assets_servers_collection().update_one({'_id': self.aid}, {'$set': {'name': 'old-host'}})
        row = (await self.month())['records'][0]
        for category in M.CATEGORY_COLLECTIONS:
            if category == '서버':
                continue
            with self.subTest(category=category):
                identifier = ObjectId()
                collection = M.get_asset_collection(category)
                await collection.insert_one({'_id': identifier, 'name': f'{category}-01', 'ip': '192.0.2.30'})
                body = {'month': '2026-09', 'source_id': str(self.sid),
                        'mappings': [{'row_key': row['key'], 'asset_id': str(identifier)}]}
                response = await self.client.post('/resources/preview', json=body)
                self.assertEqual(response.status_code, 200, response.text)
                mapped = response.json()['records'][0]
                self.assertEqual(mapped['mapping_state'], 'manual')
                self.assertEqual(mapped['asset']['id'], str(identifier))
                self.assertEqual(mapped['asset']['category'], category)
                await collection.update_one({'_id': identifier}, {'$set': {'is_deleted': True}})
                self.assertEqual((await self.client.post('/resources/preview', json=body)).status_code, 422)
        self.assertIsNone((await self.month())['records'][0]['asset'])

    async def test_ip_match_without_hostname_only_suggests_asset_to_review(self):
        await self.save()
        await M.get_assets_servers_collection().update_one({'_id': self.aid}, {'$set': {'name': 'old-host'}})
        row = (await self.month())['records'][0]
        self.assertIsNone(row['asset']); self.assertEqual(row['candidate']['id'], str(self.aid))
        await M.get_assets_servers_collection().update_one({'_id': self.bid}, {'$set': {'ip': '192.0.2.1'}})
        row = (await self.month())['records'][0]
        self.assertIsNone(row['asset']); self.assertIsNone(row['candidate'])

    async def test_deleted_targets_stay_visible_until_removed(self):
        await self.save()
        await M.get_assets_servers_collection().delete_one({'_id': self.aid})
        data = await self.month()
        self.assertTrue(data['items'][0]['asset']['is_deleted'])
        self.assertEqual(data['items'][0]['records'], [])
        await self.save([], 1)

    async def test_latest_same_month_and_strict_previous_calendar_month(self):
        await self.save()
        july = deepcopy(self.source); july.update(_id=ObjectId(), report_date='2026-07-17')
        latest = deepcopy(self.source); latest.update(_id=ObjectId(), report_date='2026-09-20')
        await M.get_db()[M.HEALTH_REPORTS].insert_many([july, latest])
        data = await self.month()
        self.assertEqual(data['source']['id'], str(latest['_id']))
        self.assertIsNone(data['comparison'])
        self.assertEqual((await self.month('2026-10'))['records'], [])

    async def test_browse_same_month_uploads_without_changing_latest_or_report_snapshot(self):
        await self.save()
        latest = deepcopy(self.source)
        latest.update(_id=ObjectId(), report_date='2026-09-20')
        latest['summary'][0]['cpu'] = '40%'
        august = deepcopy(self.source)
        august.update(_id=ObjectId(), report_date='2026-08-17')
        await M.get_db()[M.HEALTH_REPORTS].insert_many([latest, august])
        data = await self.month()
        self.assertEqual([s['id'] for s in data['sources']], [str(latest['_id']), str(self.sid)])
        response = await self.client.get('/resources', params={'month': '2026-09', 'source_id': str(self.sid)})
        self.assertEqual(response.status_code, 200, response.text)
        older = response.json()
        self.assertEqual(older['source']['id'], str(self.sid))
        self.assertEqual(older['records'][0]['cpu']['value'], 0)
        self.assertEqual(older['items'][0]['records'][0]['cpu']['value'], 0)
        self.assertEqual(older['comparison']['id'], str(august['_id']))
        self.assertEqual((await self.month())['source']['id'], str(latest['_id']))
        _, snapshot = await reports.snapshot(Preview(month='2026-09'))
        self.assertEqual(snapshot['source']['id'], str(latest['_id']))
        self.assertEqual((await self.month('2026-10'))['sources'], [])

    async def test_browse_rejects_wrong_month_missing_or_invalid_upload(self):
        for month, source_id in [('2026-08', str(self.sid)), ('2026-09', str(ObjectId())), ('2026-09', 'invalid')]:
            response = await self.client.get('/resources', params={'month': month, 'source_id': source_id})
            self.assertIn(response.status_code, (400, 422), response.text)

    async def test_requires_server_check_permission(self):
        self.user = self.user.model_copy(update={'permissions': ['asset']})
        for method, path, body in [('GET', '/resources?month=2026-09', None), ('GET', '/resources/targets', None), ('POST', '/resources/preview', {'month': '2026-09', 'source_id': str(self.sid), 'mappings': []}), ('PUT', '/resources/targets', {'version': 0, 'asset_ids': []}), ('PUT', f'/resources/{self.sid}/mappings', {'mappings': [{'row_key': 'row', 'asset_id': str(self.aid)}]})]:
            response = await self.client.request(method, path, json=body)
            self.assertEqual(response.status_code, 403)
