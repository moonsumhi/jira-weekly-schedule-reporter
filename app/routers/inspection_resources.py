"""Regular resource inspections reference canonical server assets; measurements remain historical."""
from base64 import b64decode
from datetime import date, timedelta
from io import BytesIO
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from PIL import Image
from pydantic import BaseModel, Field, field_validator
from pymongo.errors import DuplicateKeyError

from app.models.user import UserPublic
from app.routers.admin import require_admin
from app.routers.inspection_tasks import Month, require_inspection
from app.routers.monthly_inspection_reports import Mapping
from app.services import monthly_inspection_reports as reports
from app.services import inspection_service as tasks
from app.services import inspection_hostnames
from app.services import asset_catalog
from app.services.resource_asset_links import (
    RESOURCE_MAPPINGS, RESOURCE_HOST_ALIASES, saved_links, other_server_actions,
    action_history_pipeline, action_images_out, resource_action_out,
)
from app.db.mongo import MongoClientManager as M
from app.utils.mongo import oid

router = APIRouter()
User = Annotated[UserPublic, Depends(require_inspection)]
SETTING = 'inspection_resource_targets'


class Targets(BaseModel):
    version: int = Field(ge=0)
    asset_ids: list[str] = Field(max_length=500)

    @field_validator('asset_ids')
    @classmethod
    def unique_assets(cls, values):
        values = [str(oid(value)) for value in values]
        if len(set(values)) != len(values):
            raise ValueError('같은 자산을 중복 선택할 수 없습니다.')
        return values


class ResourcePreview(BaseModel):
    month: Month
    source_id: str = Field(min_length=24, max_length=24)
    mappings: list[Mapping] = Field(default_factory=list, max_length=5000)


class ResourceMappingChange(Mapping):
    month: Month


ActionStatus = Literal['unregistered', 'pending', 'resolved']


class ActionStatusChange(BaseModel):
    month: Month
    row_key: str = Field(min_length=1, max_length=80)
    previous: ActionStatus
    status: ActionStatus
    memo: str = Field(default='', max_length=10000)
    previous_memo: str = ''
    additional_images: list[str] = Field(default_factory=list)


def validate_evidence(images: list[str]):
    formats = {'data:image/png;base64': 'PNG', 'data:image/jpeg;base64': 'JPEG',
               'data:image/webp;base64': 'WEBP', 'data:image/gif;base64': 'GIF'}
    for src in images:
        header, _, payload = src.partition(',')
        if len(payload) > 4 * 1024 * 1024:  # 3 MiB before base64 encoding
            raise HTTPException(422, '증빙 이미지는 한 장당 3MB 이하로 첨부해 주세요.')
        try:
            if header not in formats:
                raise ValueError
            with Image.open(BytesIO(b64decode(payload, validate=True)), formats=[formats[header]]) as image:
                image.verify()
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
            raise HTTPException(422, '증빙 이미지를 확인해 주세요. PNG, JPG, GIF, WebP 파일만 첨부할 수 있습니다.')


@router.get('/{source_id}/action-history')
async def server_action_history(source_id: str, row_key: str, user: User):
    contexts = await other_server_actions(source_id, row_key)
    if not contexts:
        return []
    col = M.get_db()[M.HEALTH_ACTIONS]
    items = [resource_action_out(a, contexts[a['_id']])
             async for a in col.aggregate(action_history_pipeline(contexts))]
    return sorted(items, key=lambda a: (a['report_date'], a['updated_at'] or a['created_at'] or '', a['id']),
                  reverse=True)


@router.get('/{source_id}/action-history/{action_id}/images')
async def server_action_images(source_id: str, action_id: str, row_key: str, user: User):
    key = oid(action_id)
    contexts = await other_server_actions(source_id, row_key)
    if key not in contexts:
        raise HTTPException(404, '해당 서버의 조치 이력을 찾을 수 없습니다.')
    doc = await M.get_db()[M.HEALTH_ACTIONS].find_one(
        {'_id': key, 'report_id': contexts[key]['source_id']}, {'images': 1})
    if not doc:
        raise HTTPException(404, '조치 내역이 삭제되었습니다.')
    return {'images': action_images_out(doc)}


@router.patch('/{source_id}/action-status', status_code=204)
async def change_action_status(source_id: str, body: ActionStatusChange, user: User):
    if not user.is_internal:
        raise HTTPException(403, '내부 사용자만 조치 상태를 변경할 수 있습니다.')
    if body.additional_images and body.status != 'resolved':
        raise HTTPException(422, '조치 완료 시에만 증빙 이미지를 추가할 수 있습니다.')
    source = await reports.source_doc(source_id, body.month)
    projection = {'host_name': 1, 'is_resolved': 1, 'updated_at': 1}
    if body.status == 'resolved':
        projection['memo'] = 1
    hostname, action = await reports.resource_action(source, body.row_key, projection=projection)
    # An explicit null means 미조치 while keeping the original memo and evidence.
    states = {'unregistered': None, 'pending': False, 'resolved': True}
    current = action.get('is_resolved', True) if action else None
    conflict = '조치 상태가 변경되었습니다. 최신 상태를 확인하고 다시 선택해 주세요.'
    if current != states[body.previous]:
        raise HTTPException(409, conflict)
    if body.status == body.previous:
        return
    values = {'is_resolved': states[body.status], 'updated_at': reports.now(),
              'actor': user.full_name or user.email, 'actor_email': user.email}
    if body.status == 'resolved':
        reports.validate_action_memo(True, body.memo)
        if (action or {}).get('memo', '') != body.previous_memo:
            raise HTTPException(409, '조치 내용이 변경되었습니다. 최신 내용을 확인하고 다시 작성해 주세요.')
        values['memo'] = body.memo.strip()
        validate_evidence(body.additional_images)
    col = M.get_db()[M.HEALTH_ACTIONS]
    if action:
        expected = {k: action.get(k) for k in ('_id', 'updated_at', 'is_resolved')}
        if body.status == 'resolved':
            expected['memo'] = action.get('memo')
        update = {'$set': values}
        if body.additional_images:
            # Only read the selected action's evidence, never all images in the source.
            existing = await col.find_one(expected)
            if not existing:
                raise HTTPException(409, conflict)
            reports.size_guard({**existing, **values, 'images': existing.get('images', []) + body.additional_images})
            update['$push'] = {'images': {'$each': body.additional_images}}
        result = await col.update_one(expected, update)
        if not result.matched_count:
            raise HTTPException(409, conflict)
    else:
        new_action = {**reports.new_resource_action(str(source['_id']), hostname),
                      'memo': '', 'images': body.additional_images, **values}
        reports.size_guard(new_action)
        try:
            await col.insert_one(new_action)
        except DuplicateKeyError:
            raise HTTPException(409, conflict)


async def internal_mapping_writer(user: User):
    if not user.is_internal:
        raise HTTPException(403, '내부 사용자만 자산 연결을 저장할 수 있습니다.')
    return user


ResourceMappingWriter = Annotated[UserPublic, Depends(internal_mapping_writer)]


async def hostname_admin(user: Annotated[UserPublic, Depends(require_admin)]):
    if not user.is_internal:
        raise HTTPException(403, '자산 호스트명 변경은 내부 접속에서만 사용할 수 있습니다.')
    return user


HostnameAdmin = Annotated[UserPublic, Depends(hostname_admin)]


class HostnameChanges(BaseModel):
    revision: str = Field(pattern=r'^[0-9a-f]{64}$')
    asset_ids: list[str] = Field(min_length=1, max_length=5000)

    @field_validator('asset_ids')
    @classmethod
    def unique_assets(cls, values):
        return Targets.unique_assets(values)


@router.get('/{source_id}/hostnames/preview')
async def preview_hostnames(source_id: str, user: HostnameAdmin):
    data, _ = await inspection_hostnames.preview(source_id)
    return reports.clean(data)


@router.post('/{source_id}/hostnames/apply')
async def apply_hostnames(source_id: str, body: HostnameChanges, user: HostnameAdmin):
    return await inspection_hostnames.apply(source_id, body.revision, body.asset_ids, user)


async def target_state():
    config = await M.get_db()[M.APP_SETTINGS].find_one({'_id': SETTING}) or {'version': 0, 'asset_ids': []}
    assets = await M.get_assets_servers_collection().find({'_id': {'$in': [oid(i) for i in config['asset_ids']]}}).to_list(None)
    by_id = {str(a['_id']): tasks.asset_snapshot(a) for a in assets}
    return config, [by_id.get(i) or {'id': i, 'name': '삭제된 자산', 'ip': '', 'asset_name': '', 'status': '', 'is_deleted': True} for i in config['asset_ids']]


@router.get('/targets')
async def get_targets(user: User):
    config, assets = await target_state()
    return {'version': config['version'], 'assets': assets}


@router.put('/targets')
async def save_targets(body: Targets, user: User):
    assets = await tasks.resolve_assets(body.asset_ids, category='서버')
    values = {'asset_ids': body.asset_ids, 'version': body.version + 1,
              'updated_at': reports.now(), 'updated_by': user.id}
    col = M.get_db()[M.APP_SETTINGS]
    if body.version == 0:
        try:
            await col.insert_one({'_id': SETTING, **values})
        except DuplicateKeyError:
            raise HTTPException(409, '다른 사용자가 점검 대상을 변경했습니다. 새로고침 후 다시 선택해 주세요.')
    else:
        result = await col.update_one({'_id': SETTING, 'version': body.version}, {'$set': values})
        if not result.matched_count:
            raise HTTPException(409, '다른 사용자가 점검 대상을 변경했습니다. 새로고침 후 다시 선택해 주세요.')
    return {'version': values['version'], 'assets': assets}


@router.get('')
async def list_resources(month: Month, user: User, source_id: str | None = None):
    return await resource_view(month, source_id, persisted=True)


@router.post('/preview')
async def preview_resources(body: ResourcePreview, user: ResourceMappingWriter):
    source = await reports.source_doc(body.source_id, body.month)
    rows = reports.resource_rows(source)
    rows_by_key = {row['key']: row for row in rows}
    if len({mapping.row_key for mapping in body.mappings}) != len(body.mappings):
        raise HTTPException(422, 'A source row cannot have duplicate asset mappings.')
    if any(mapping.row_key not in rows_by_key for mapping in body.mappings):
        raise HTTPException(422, 'Inspection source changed. Refresh and select the asset again.')

    selected_ids = {mapping.asset_id for mapping in body.mappings if mapping.asset_id}
    active_assets = await asset_catalog.asset_map(selected_ids, include_deleted=False)
    if selected_ids - active_assets.keys():
        raise HTTPException(422, 'The asset was deleted or does not exist. Select an active asset.')

    for mapping in body.mappings:
        await persist_resource_mapping(
            source, rows_by_key[mapping.row_key], mapping.asset_id, user, active_assets,
        )
    return await resource_view(body.month, body.source_id, persisted=True)


async def resource_view(month, source_id=None, mappings=(), persisted=False):
    config, targets = await target_state()
    source = await reports.source_doc(source_id, month) if source_id else await reports.latest_source(month)
    sources = await M.get_db()[M.HEALTH_REPORTS].find(
        {'report_date': {'$gte': month + '-01', '$lt': tasks.next_month(month) + '-01'}},
        {'report_date': 1, 'report_title': 1, 'uploaded_at': 1, 'uploaded_by': 1},
    ).sort([('report_date', -1), ('uploaded_at', -1), ('_id', -1)]).to_list(None)
    previous_month = (date.fromisoformat(month + '-01') - timedelta(days=1)).strftime('%Y-%m')
    comparison = await reports.latest_source(previous_month) if source else None
    # Evidence is loaded by the detail panel; do not duplicate base64 images in list rows.
    override_automatic_keys = set()
    if source and persisted:
        links = await saved_links({str(source['_id']): reports.resource_rows(source)})
        mappings = [Mapping(row_key=key, asset_id=aid) for (_, key), aid in links.items()]
        override_automatic_keys = {m.row_key for m in mappings}

    rows, _ = await reports.resource_snapshot(
        source, comparison, include_images=False, mappings_input=mappings,
        override_automatic_keys=override_automatic_keys,
    )
    target_ids = {a['id'] for a in targets}
    items = [{'asset': asset, 'records': [r for r in rows if (r.get('asset') or {}).get('id') == asset['id']]} for asset in targets]
    other = [r for r in rows if (r.get('asset') or {}).get('id') not in target_ids]
    return reports.clean({'month': month, 'version': config['version'], 'items': items,
                          'sources': [reports.source_info(s) for s in sources],
                          'source': reports.source_info(source), 'comparison': reports.source_info(comparison),
                          'other_records': other, 'records': rows})


async def persist_resource_mapping(source, row, asset_id, user, active_assets=None):
    db = M.get_db()
    mapping_filter = {'source_id': str(source['_id']), 'row_key': row['key']}
    alias_id = f"{source['_id']}:{row['key']}"
    if asset_id is None:
        await db[RESOURCE_MAPPINGS].delete_one(mapping_filter)
        await db[RESOURCE_HOST_ALIASES].delete_one({'_id': alias_id})
    else:
        if active_assets is None:
            active_assets = await asset_catalog.asset_map([asset_id], include_deleted=False)
        if asset_id not in active_assets:
            raise HTTPException(422, 'The asset was deleted or does not exist. Select an active asset.')
        now = reports.now()
        mapping_doc = {
            **mapping_filter, 'asset_id': asset_id,
            'updated_at': now, 'updated_by': user.id,
        }
        await db[RESOURCE_MAPPINGS].update_one(mapping_filter, {'$set': mapping_doc}, upsert=True)

        hostname = reports.host(row['host_name'])
        if hostname:
            alias_doc = {
                '_id': alias_id, 'hostname': hostname,
                'short_hostname': reports.short_host(hostname),
                'source_id': str(source['_id']), 'row_key': row['key'],
                'asset_id': asset_id, 'updated_at': now, 'updated_by': user.id,
            }
            await db[RESOURCE_HOST_ALIASES].replace_one({'_id': alias_id}, alias_doc, upsert=True)
        else:
            await db[RESOURCE_HOST_ALIASES].delete_one({'_id': alias_id})


@router.put('/{source_id}/mappings')
async def save_connections(source_id: str, body: ResourceMappingChange, user: ResourceMappingWriter):
    source = await reports.source_doc(source_id, body.month)
    rows = reports.resource_rows(source)
    row = next((item for item in rows if item['key'] == body.row_key), None)
    if row is None:
        raise HTTPException(422, 'Inspection source changed. Refresh and select the asset again.')
    await persist_resource_mapping(source, row, body.asset_id, user)
    return await resource_view(body.month, source_id, persisted=True)
