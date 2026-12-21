"""Resolve saved resource links and the actions belonging to an asset."""
from collections import Counter, defaultdict
from datetime import date, timedelta
import re

from bson import ObjectId
from fastapi import HTTPException

from app.db.mongo import MongoClientManager as M
from app.utils.mongo import fmt_dt
from app.services import asset_catalog, monthly_inspection_reports as reports

RESOURCE_MAPPINGS = 'inspection_resource_mappings'
RESOURCE_HOST_ALIASES = 'inspection_resource_hostname_aliases'


async def saved_links(rows_by_source):
    """Explicit row links take precedence over unambiguous approved aliases."""
    db = M.get_db()
    keys = {(sid, row['key']) for sid, rows in rows_by_source.items() for row in rows}
    if not keys:
        return {}
    saved = {(m['source_id'], m['row_key']): m['asset_id'] async for m in db[RESOURCE_MAPPINGS].find(
        {'source_id': {'$in': list(rows_by_source)}})
        if m.get('asset_id') and (m['source_id'], m['row_key']) in keys}
    unique = {}
    for sid, rows in rows_by_source.items():
        counts = Counter(reports.short_host(r['host_name']) for r in rows if not r['hostname_missing'])
        for row in rows:
            short = reports.short_host(row['host_name'])
            if not row['hostname_missing'] and counts[short] == 1:
                unique[sid, row['key']] = short
    aliases = defaultdict(set)
    if unique:
        async for alias in db[RESOURCE_HOST_ALIASES].find({'short_hostname': {'$in': list(set(unique.values()))}}):
            aliases[alias['short_hostname']].add(alias['asset_id'])
    ids = set(saved.values()).union(*aliases.values())
    active = await asset_catalog.asset_map(ids, include_deleted=False)
    links = {key: aid for key, aid in saved.items() if aid in active}
    for key, short in unique.items():
        candidates = aliases[short] & active.keys()
        if key not in links and len(candidates) == 1:
            links[key] = next(iter(candidates))
    return links


def _meaningful_note(text):
    compact = re.sub(r'\s+', '', text)
    return not reports.no_finding(compact) and not re.fullmatch(r'[-–—]+|null|해당없음|특이사항없음', compact, re.I)


def action_problems(row):
    """Keep the original findings, without turning healthy readings into history."""
    problems = []
    for finding in row['findings']:
        label = finding['label']
        if label.startswith('로그 · ') and not _meaningful_note(row['log_errors']):
            continue
        if label.startswith('디스크 ') and row['disk']['path']:
            label += f" ({row['disk']['path']})"
        problems.append(label)
    note = str(row['action_items']).strip()
    if _meaningful_note(note):
        problems.append(note)
    return list(dict.fromkeys(problems))


def action_images_out(doc):
    return [s for s in doc.get('images', []) if isinstance(s, str)
            and re.match(r'^data:image/(png|jpeg|jpg|gif|webp);base64,', s)]


def action_history_pipeline(contexts):
    """Drop empty resets and project only metadata, never base64 evidence."""
    return [
        {'$match': {'_id': {'$in': list(contexts)}, '$or': [
            {'is_resolved': {'$ne': None}}, {'is_resolved': {'$exists': False}},
            {'memo': {'$regex': r'\S'}}, {'images.0': {'$exists': True}},
        ]}},
        {'$project': {'entry_type': {'$literal': 'resource_action'}, 'host_name': 1, 'memo': 1,
                      'is_resolved': 1, 'actor': 1, 'created_at': 1, 'updated_at': 1,
                      'image_count': {'$size': {'$ifNull': ['$images', []]}}}},
    ]


def resource_action_out(action, context):
    return {'type': 'resource_action', 'id': str(action['_id']), 'report_date': context['report_date'],
            'problems': action_problems(context['record']),
            'host_name': action['host_name'], 'is_resolved': action.get('is_resolved', True),
            'memo': action.get('memo') or '', 'actor': action.get('actor') or '',
            'created_at': fmt_dt(action.get('created_at')), 'updated_at': fmt_dt(action.get('updated_at')),
            'image_count': action['image_count']}


def _host_patterns(short_names):
    return [re.compile(r'^\s*' + re.escape(name) + r'(?:\.|\s*$)', re.I) for name in short_names if name]


def _matching_rows(field, short_names):
    # Include siblings with the same short name to detect ambiguous FQDNs.
    name = {'$toLower': {'$trim': {'input': {'$ifNull': ['$$row.host_name', '']}}}}
    short = {'$arrayElemAt': [{'$split': [name, '.']}, 0]}
    return {'$filter': {'input': f'${field}', 'as': 'row',
                        'cond': {'$in': [short, {'$literal': list(short_names)}]}}}


async def asset_action_contexts(asset, source_id=None):
    """Join live actions to their own upload, never to a newer month's readings."""
    if asset.get('is_deleted'):
        return {}
    db = M.get_db()
    aid = str(asset['_id'])
    shorts = {reports.short_host(asset.get('name'))}
    linked = set()
    async for alias in db[RESOURCE_HOST_ALIASES].find({'asset_id': aid}, {'short_hostname': 1, 'source_id': 1, 'row_key': 1}):
        shorts.add(alias['short_hostname'])
        linked.add((alias.get('source_id'), alias.get('row_key')))
    # Only fall back to searching an entire upload for legacy links without aliases.
    legacy = {m['source_id'] async for m in db[RESOURCE_MAPPINGS].find({'asset_id': aid}, {'source_id': 1, 'row_key': 1})
              if (m['source_id'], m['row_key']) not in linked}
    query = {'host_name': {'$in': _host_patterns(shorts)}}
    if legacy:
        query = {'$or': [query, {'report_id': {'$in': list(legacy)}}]}
    if source_id is not None:
        query['report_id'] = source_id
    return await _action_contexts(query, aid)


async def _action_contexts(query, aid, *, unlinked_host=None):
    db = M.get_db()
    actions = defaultdict(list)
    async for action in db[M.HEALTH_ACTIONS].find(query, {'report_id': 1, 'host_name': 1}):
        sid = action.get('report_id')
        name = reports.host(action.get('host_name'))
        if name and ObjectId.is_valid(sid) and (not unlinked_host or name == unlinked_host):
            actions[sid, name].append(action['_id'])
    if not actions:
        return {}

    names = {reports.short_host(name) for _, name in actions}
    source_ids = {ObjectId(sid) for sid, _ in actions}
    projection = {'report_date': 1, **{k: _matching_rows(k, names) for k in ('summary', 'servers')}}
    rows_by_source, dates = {}, {}
    async for source in db[M.HEALTH_REPORTS].find({'_id': {'$in': list(source_ids)}}, projection):
        sid = str(source['_id'])
        rows_by_source[sid] = reports.resource_rows(source)
        dates[sid] = source.get('report_date', '')
    links = await saved_links(rows_by_source)
    servers = await M.get_assets_servers_collection().find(
        {'is_deleted': {'$ne': True}, 'name': {'$in': _host_patterns(names)}}, {'name': 1}).to_list(None)
    contexts = {}
    for sid, rows in rows_by_source.items():
        reports.connect_resource_assets(rows, servers)
        counts = Counter(reports.host(r['host_name']) for r in rows)
        for row in rows:
            name = reports.host(row['host_name'])
            ids = actions.get((sid, name), [])
            if row['hostname_missing'] or counts[name] != 1 or len(ids) != 1:
                continue
            target = links.get((sid, row['key']), (row['asset'] or {}).get('id'))
            if unlinked_host and row['mapping_state'] != 'unmatched':
                continue
            if target == aid:
                if (sid, row['key']) in links:
                    row.update(mapping_state='manual', mapping_issue=None, candidate=None)
                contexts[ids[0]] = {'source_id': sid, 'report_date': dates[sid], 'record': row}
    return contexts


async def other_server_actions(source_id, row_key):
    """Resolve the selected row even if the current inspection has no action."""
    source = await reports.source_doc(source_id)
    sid = str(source['_id'])
    rows = reports.resource_rows(source)
    row = next((r for r in rows if r['key'] == row_key), None)
    if not row:
        raise HTTPException(404, '선택한 서버의 점검 기록을 찾을 수 없습니다.')
    name = reports.host(row['host_name'])
    if row['hostname_missing'] or sum(reports.host(r['host_name']) == name for r in rows) != 1:
        raise HTTPException(409, '호스트명으로 서버를 구분할 수 없어 조치 이력을 표시할 수 없습니다.')

    short = reports.short_host(name)
    siblings = [r for r in rows if reports.short_host(r['host_name']) == short]
    links = await saved_links({sid: siblings})
    manual = links.get((sid, row_key))
    if manual:
        asset = (await asset_catalog.asset_map([manual], include_deleted=False)).get(manual)
        if not asset:
            raise HTTPException(409, '연결된 자산이 변경되었습니다. 점검 기록을 다시 열어 주세요.')
    else:
        servers = await M.get_assets_servers_collection().find(
            {'is_deleted': {'$ne': True}, 'name': {'$in': _host_patterns([short])}}, {'name': 1}).to_list(None)
        reports.connect_resource_assets(siblings, servers)
        if row['mapping_state'] == 'ambiguous':
            raise HTTPException(409, '같은 호스트명에 여러 후보가 있습니다. 자산 연결을 확인해 주세요.')
        asset = row['asset']

    if asset:
        contexts = await asset_action_contexts({'_id': asset['id'], 'name': asset['name']})
    else:
        # Never infer a server from IP or a short-name match alone when there is no asset.
        contexts = await _action_contexts({'host_name': {'$in': _host_patterns([short])}}, None, unlinked_host=name)
    return {key: ctx for key, ctx in contexts.items()
            if ctx['source_id'] != sid or reports.host(ctx['record']['host_name']) != name}


async def add_previous_readings(row, report_date):
    """Use the same previous upload and identity rules as the resource screen."""
    try:
        month_start = date.fromisoformat(report_date).replace(day=1)
    except (ValueError, TypeError):
        return
    previous = await reports.latest_source((month_start - timedelta(days=1)).strftime('%Y-%m'))
    if previous:
        name = reports.host(row['host_name'])
        subset = {key: [r for r in previous.get(key) or [] if reports.host(r.get('host_name')) == name]
                  for key in ('summary', 'servers')}
        reports.apply_resource_deltas([row], reports.resource_rows(subset))
