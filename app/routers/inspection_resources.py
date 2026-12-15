"""Regular resource inspections reference canonical server assets; measurements remain historical."""
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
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
from app.db.mongo import MongoClientManager as M
from app.utils.mongo import oid

router = APIRouter()
User = Annotated[UserPublic, Depends(require_inspection)]
SETTING = 'inspection_resource_targets'
RESOURCE_MAPPINGS = 'inspection_resource_mappings'
RESOURCE_HOST_ALIASES = 'inspection_resource_hostname_aliases'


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
        rows = reports.resource_rows(source)
        current_keys = {row['key'] for row in rows}
        saved = await M.get_db()[RESOURCE_MAPPINGS].find(
            {'source_id': str(source['_id']), 'row_key': {'$in': list(current_keys)}}
        ).to_list(None)
        saved_by_key = {item['row_key']: item['asset_id'] for item in saved if item.get('asset_id')}
        override_automatic_keys = set(saved_by_key)

        # Reuse explicitly approved hostname links. Short names are reused only
        # when the current report and approved mappings each identify one asset.
        short_counts = {}
        for row in rows:
            if not row['hostname_missing']:
                short = reports.short_host(row['host_name'])
                short_counts[short] = short_counts.get(short, 0) + 1
        unique_hosts = [name for name, count in short_counts.items() if count == 1]
        aliases = await M.get_db()[RESOURCE_HOST_ALIASES].find(
            {'short_hostname': {'$in': unique_hosts}}
        ).to_list(None) if unique_hosts else []
        aliases_by_short = {}
        for alias in aliases:
            aliases_by_short.setdefault(alias['short_hostname'], set()).add(alias['asset_id'])
        candidate_ids = {asset_id for ids in aliases_by_short.values() for asset_id in ids}
        candidate_ids.update(saved_by_key.values())
        active_alias_assets = await asset_catalog.asset_map(candidate_ids, include_deleted=False)
        saved_by_key = {key: value for key, value in saved_by_key.items() if value in active_alias_assets}
        override_automatic_keys = set(saved_by_key)

        mappings_by_key = dict(saved_by_key)
        for row in rows:
            short = reports.short_host(row['host_name'])
            if row['key'] in mappings_by_key or short_counts.get(short) != 1:
                continue
            candidates = aliases_by_short.get(short, set()) & active_alias_assets.keys()
            if len(candidates) == 1:
                mappings_by_key[row['key']] = next(iter(candidates))
        mappings = [Mapping(row_key=key, asset_id=value) for key, value in mappings_by_key.items()]
        # An explicit human-approved alias wins over a later fuzzy hostname match.
        override_automatic_keys = set(mappings_by_key)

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
