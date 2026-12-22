"""SR deployment rounds. All changes to a round use one versioned Mongo write."""
import re
from datetime import date, datetime, timedelta, timezone

from bson import ObjectId
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from app.db.mongo import MongoClientManager as M
from app.services.sr.sr_service import is_sr_manager, is_sr_operator
from app.utils.time import KST

# 계획서의 총괄 담당자는 회차 관리 권한을 위임받는 계정(lead_id)과 별개다.
PLAN_LEAD = '차효성(데이터운영팀장)'
BEFORE = ('DRAFT', 'PLANNED')
EDITABLE = (*BEFORE, 'REVIEW')
BLOCKED = {'CANCELLED': '취소', 'REJECTED': '반려', 'ON_HOLD': '보류'}
SR_FIELDS = {key: 1 for key in (
    'sr_no', 'title', 'status', 'related_system', 'requester_name', 'assignee_id', 'assignee_name',
    'desired_deploy_date', 'deployment_required', 'deployed', 'deployed_at', 'deleted_at',
    'deployment_item', 'request_type', 'impact_scope', 'reviewer_name')}


def rounds():
    return M.get_db()['sr_deployments']


def requests():
    return M.get_db()[M.SERVICE_REQUESTS]


def check(ok, message, code=422):
    if not ok:
        raise HTTPException(code, message)


def oid(value):
    check(bool(value) and ObjectId.is_valid(value), '잘못된 ID입니다.')
    return ObjectId(value)


def can_read(user):
    return user.is_admin or ('sr' in (user.permissions or []) and is_sr_operator(user))


def has_job(user):
    return user.is_admin or 'job' in (user.permissions or [])


def controls(doc, user):
    return is_sr_manager(user) or doc['lead_id'] == str(user.id)


def allow(ok):
    check(ok, '해당 배포 작업을 수행할 권한이 없습니다.', 403)


def now():
    return datetime.now(timezone.utc)


def kst(value):
    if value is None:
        return ''
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(KST).isoformat(timespec='seconds')


def moment(value):
    if not value:
        return ''
    try:
        dt = datetime.fromisoformat(value)
        if not dt.tzinfo:
            dt = KST.localize(dt)
        return kst(dt)
    except (ValueError, OverflowError):
        raise HTTPException(422, '날짜와 시간을 확인해 주세요.')


def audit(doc, user, action, detail='', *, changes=None):
    event = {'at': kst(now()), 'actor': user.full_name or user.email,
             'actor_id': str(user.id), 'action': action, 'detail': detail}
    if changes:
        event['changes'] = changes
    doc['history'].append(event)


def validate_month(month):
    check(re.fullmatch(r'[1-9]\d{3}-(0[1-9]|1[0-2])', month), '배포 월을 확인해 주세요.')


def deployment_date(doc):
    first = date.fromisoformat(doc['month'] + '-01')
    return first + timedelta(days=(3 - first.weekday()) % 7 + 14 * (doc['number'] - 1))


def on_deployment_date(doc, start, end):
    """Keep the time of older, manually dated rounds without rewriting their issued editions."""
    if not start or not end:
        return '', ''
    day = deployment_date(doc)
    last = day + timedelta(days=int(start[:10] != end[:10]))
    return day.isoformat() + start[10:], last.isoformat() + end[10:]


def actual_times(doc):
    if 'actual_start' in doc:
        return doc['actual_start'], doc['actual_end']
    # Legacy execution records only describe an interval if both values were recorded.
    if doc.get('started') and doc.get('ended'):
        return doc['started'], doc['ended']
    return '', ''


def report_times(doc, kind):
    start, end = doc['start'], doc['end']
    if kind == 'RESULT':
        actual_start, actual_end = actual_times(doc)
        if actual_start:
            start, end = actual_start, actual_end
    start, end = on_deployment_date(doc, start, end)
    return {'start': start, 'end': end}


def checked_times(doc, start, end):
    check(start is not None and end is not None, '시작과 종료 시간을 함께 입력해 주세요.')
    if not start and not end:
        return '', ''
    check(start and end and 'T' in start and 'T' in end, '시작과 종료 시간을 함께 입력해 주세요.')
    start, end = moment(start), moment(end)
    day = deployment_date(doc)
    check(start[:10] == day.isoformat(), f'정기 배포일은 {day.isoformat()}(목)입니다.')
    check(start < end and end[:10] <= (day + timedelta(days=1)).isoformat(),
          '종료 시간은 시작 이후로 당일 또는 다음 날까지 지정해 주세요.')
    return start, end


async def create(month, user):
    allow(is_sr_manager(user))
    validate_month(month)
    for number in (1, 2):
        key = f'{month}-{number}'
        doc = {'month': month, 'number': number, 'version': 1, 'phase': 'DRAFT',
               'lead_id': '', 'lead_name': '', 'start': '', 'end': '',
               'items': [], 'links': [], 'history': [], 'reports': [], 'baseline': 0}
        audit(doc, user, '정기 회차 생성', key)
        try:
            await rounds().update_one({'_id': key}, {'$setOnInsert': doc}, upsert=True)
        except DuplicateKeyError:
            if not await rounds().find_one({'_id': key}):
                raise


def round_phase(doc):
    # 이전에 시작 시각만 기록한 회차도 바로 결과를 작성할 수 있다.
    return 'REVIEW' if doc['phase'] == 'RUNNING' else doc['phase']


async def get(key, version=None):
    doc = await rounds().find_one({'_id': key})
    check(doc, '배포 회차를 찾을 수 없습니다.', 404)
    if version is not None:
        check(doc['version'] == version, '다른 사용자가 변경했습니다. 최신 값과 비교해 주세요.', 409)
    doc['phase'] = round_phase(doc)
    return doc


def included(row):
    return not row.get('removed') and not row.get('incoming')


def occupied(row):
    return included(row) and (not row.get('applied') or bool(row.get('moving'))) and not row.get('to')


async def save(doc, user, action, detail='', *, changes=None, finishing=False):
    # A sparse unique multikey index covers outstanding SRs across rounds.
    active = [r['sr_id'] for r in doc['items'] if occupied(r)] if doc['phase'] in EDITABLE else []
    if doc.get('completion'):
        active = [sid for sid in doc.get('active', []) if sid in doc['completion']['jobs']]
    if active:
        doc['active'] = active
    else:
        doc.pop('active', None)
    audit(doc, user, action, detail, changes=changes)
    version = doc['version']
    doc['version'] += 1
    try:
        match = {'_id': doc['_id'], 'version': version, 'completion': {'$exists': finishing}}
        res = await rounds().replace_one(match, doc)
    except DuplicateKeyError:
        other = await rounds().find_one({'_id': {'$ne': doc['_id']}, 'active': {'$in': active}}, {'_id': 1})
        raise HTTPException(409, f"이미 편성된 SR입니다. 기존 회차 {(other or {}).get('_id', '')}를 확인하세요.")
    check(res.matched_count, '회차가 변경되었습니다. 최신 값과 비교해 주세요.', 409)


def find(doc, sid):
    return next((r for r in doc['items'] if r['sr_id'] == sid), None)


def item(doc, sid):
    row = find(doc, sid)
    check(row and included(row), '대상 SR이 없습니다.', 404)
    return row


async def unassigned_query():
    assigned = await rounds().distinct('active')
    return {'deleted_at': None, 'status': {'$ne': 'DRAFT'},
            '_id': {'$nin': [oid(sid) for sid in assigned]}}


def blocked(sr, row=None):
    if not sr or sr.get('deleted_at') is not None:
        return '삭제'
    if sr['status'] == 'DRAFT':
        return '임시저장'
    if row is None:
        return ''
    # 편성 당시의 값은 허용하고, 편성 이후 새로 발생한 실행 제한만 확인한다.
    # 이전 버전에서는 배포 필요·미배포 건만 편성할 수 있었다.
    initial = row.get('at_selection', {})
    if initial.get('deployment_required', True) and not sr.get('deployment_required'):
        return '배포 불필요'
    if not initial.get('deployed') and (sr.get('deployed') or sr.get('deployed_at')):
        return '기배포'
    if initial.get('status') != sr['status']:
        return BLOCKED.get(sr['status'], '')
    return ''


def brief(sr):
    return {'sr_id': str(sr['_id']), 'sr_no': sr['sr_no'], 'title': sr['title'],
            'status': sr['status'], 'system': sr.get('related_system') or '',
            'request_type': sr.get('request_type') or '', 'impact_scope': sr.get('impact_scope') or '',
            'reviewer_name': sr.get('reviewer_name') or '', 'requester_name': sr.get('requester_name') or '',
            'assignee_id': str(sr.get('assignee_id') or ''), 'assignee': sr.get('assignee_name') or '',
            'desired': kst(sr.get('desired_deploy_date'))[:10]}


async def sources(ids):
    return {str(sr['_id']): sr async for sr in requests().find(
        {'_id': {'$in': [oid(i) for i in ids]}}, SR_FIELDS)}


async def live_items(doc):
    """Refresh the round and return the same SR records for permission checks."""
    current = await sources([r['sr_id'] for r in doc['items']])
    for r in doc['items']:
        sr = current.get(r['sr_id'])
        if sr and not sr.get('deleted_at'):
            r.update(brief(sr))
        r['blocked'] = '' if r.get('applied') or r.get('processing') else blocked(sr, r)
        if r['blocked'] and doc['phase'] == 'REVIEW' and included(r) and not r.get('result'):
            r['result'] = {'outcome': 'SKIPPED', 'note': r['blocked']}
    return current


async def available(query='', review=False, offset=0):
    keyword = query.strip()
    q = await unassigned_query()
    if review:
        q['$or'] = [
            {'status': 'CLOSED', 'deployment_required': True, 'deployed': {'$ne': True}},
            {'deployed': True, 'deployed_at': None},
            {'deployed': {'$ne': True}, 'deployed_at': {'$ne': None}}]
    if keyword:
        q['$and'] = [{'$or': [{k: {'$regex': re.escape(keyword), '$options': 'i'}}
                               for k in ('sr_no', 'title')]}]
    cursor = requests().find(q, SR_FIELDS).sort('sr_no', -1).skip(offset).limit(51)
    matches = [sr async for sr in cursor]
    rows = [{**brief(sr), 'blocked': blocked(sr)} for sr in matches[:50]]
    return {'items': rows, 'more': len(matches) > 50}


def lead_query():
    return {'is_blocked': {'$ne': True}, '$or': [{'is_admin': True}, {'$and': [{'permissions': 'sr'},
            {'permissions': {'$in': ['sr_operator', 'sr_manager']}}]}]}


def schedule_label(start, end, empty='시간 미정'):
    return f"{start} ~ {end}" if start else empty


async def schedule(doc, body, user):
    allow(controls(doc, user))
    plan = body.start is not None or body.end is not None
    actual = body.actual_start is not None or body.actual_end is not None
    delegate = body.lead_id is not None and body.lead_id != doc['lead_id']
    check(plan or actual or delegate, '변경할 시간을 입력해 주세요.')
    events = []
    if plan or delegate:
        check(doc['phase'] in BEFORE, '결과 작성 중에는 실제 배포 시간만 변경할 수 있습니다.', 409)
    if plan:
        start, end = checked_times(doc, body.start, body.end)
        if (start, end) != (doc['start'], doc['end']):
            before = schedule_label(doc['start'], doc['end'])
            events.append(('계획 배포 일정 변경', before + ' → ' + schedule_label(start, end)))
            doc.update(start=start, end=end)
    if delegate:
        allow(is_sr_manager(user))
        name = ''
        if body.lead_id:
            lead = await M.get_users_collection().find_one({'_id': oid(body.lead_id), **lead_query()})
            check(lead, '회차 관리를 위임할 SR 처리자 또는 관리자를 선택해 주세요.')
            name = lead.get('full_name') or lead['email']
        events.append(('회차 관리 권한 변경', (doc['lead_name'] or '위임 없음') + ' → ' + (name or '위임 없음')))
        doc.update(lead_id=body.lead_id, lead_name=name)
    if actual:
        if doc['phase'] == 'CLOSED':
            allow(is_sr_manager(user))
            check(any(r['kind'] == 'RESULT' and not r['final'] for r in doc['reports']),
                  '배포결과서 개정판을 먼저 만들어 주세요.', 409)
        else:
            check(doc['phase'] in ('PLANNED', 'REVIEW'), '계획 확정 후 실제 배포 시간을 입력해 주세요.', 409)
        start, end = checked_times(doc, body.actual_start, body.actual_end)
        old = actual_times(doc)
        if (start, end) != old:
            before = schedule_label(*old, empty='계획 시간 사용')
            after = schedule_label(start, end, '계획 시간 사용')
            events.append(('실제 배포 일정 변경', before + ' → ' + after))
            doc.update(actual_start=start, actual_end=end)
    if not events:
        return
    # Only synchronize the edited window. Unrelated SR/work-document changes still require refresh.
    for report in doc['reports']:
        if report['final'] or (report['kind'] == 'PLAN' and not plan):
            continue
        snap = report['snapshot']
        snap.update(report_times(doc, report['kind']))
        if actual and report['kind'] == 'RESULT':
            snap.pop('started', None)
            snap.pop('ended', None)
    for event in events[:-1]:
        audit(doc, user, *event)
    await save(doc, user, *events[-1])


def new_item(sr):
    initial = {'status': sr['status'], 'deployment_required': bool(sr.get('deployment_required')),
               'deployed': bool(sr.get('deployed') or sr.get('deployed_at'))}
    return {**brief(sr), 'at_selection': initial, 'scheduled': '', 'result': None, 'applied': False, 'error': '',
            'document_note': '', 'completed': False}


def link_targets(ref):
    """One document per round, with a possible matching plan per SR."""
    pairs = {p['sr_id']: p['plan_id'] for p in ref.get('plan_pairs', [])}
    return {sid: pairs.get(sid, ref['plan_id']) for sid in ref['sr_ids']}


def set_link_targets(ref, targets):
    ref['sr_ids'] = list(targets)
    ref.pop('plan_pairs', None)
    plans = set(targets.values())
    ref['plan_id'] = next(iter(plans)) if len(plans) == 1 else ''
    if len(plans) > 1:
        ref['plan_pairs'] = [{'sr_id': sid, 'plan_id': pid} for sid, pid in targets.items() if pid]


def unlink_target(doc, sid, entry_id=None):
    for ref in list(doc['links']):
        if sid not in ref['sr_ids']:
            continue
        targets = link_targets(ref)
        if entry_id is None or ref['id'] == entry_id:
            del targets[sid]
        elif targets[sid] == entry_id:
            targets[sid] = ''
        else:
            continue
        if targets:
            set_link_targets(ref, targets)
        else:
            doc['links'].remove(ref)


def sync_result_draft(doc, *, added=(), removed=None):
    """Apply only this selection change, preserving other edits and pending source updates."""
    if doc['phase'] != 'REVIEW':
        return
    from app.services.sr import deployment_reports as reports

    draft = reports.latest(doc, 'RESULT')
    if not draft or draft['final']:
        return
    snap = draft['snapshot']
    if removed:
        snap['items'] = [row for row in snap['items'] if row['sr_id'] != removed]
        unlink_target(snap, removed)
    for row in added:
        snap['items'].append(reports.snapshot_item(row, 'RESULT'))
    reports.update_notes(draft, {})


async def add(doc, body, user):
    check(doc['phase'] in EDITABLE, '편성할 수 없는 회차입니다.', 409)
    check(len(set(body.ids)) == len(body.ids), '같은 SR이 중복되었습니다.')
    if doc['phase'] == 'REVIEW':
        allow(controls(doc, user))
    data = await sources(body.ids)
    pending = await rounds().find_one({'items': {'$elemMatch': {
        'sr_id': {'$in': body.ids}, '$or': [{'incoming': True}, {'moving': {'$exists': True}}]}}})
    check(not pending, '이동 중인 SR이 있습니다.', 409)
    added = []
    for sid in body.ids:
        sr = data.get(sid)
        reason = blocked(sr)
        check(not reason, f"{(sr or {}).get('sr_no', 'SR')} · {reason}")
        allow(controls(doc, user) or str(sr.get('assignee_id')) == str(user.id))
        old = find(doc, sid)
        check(not old or old.get('removed'), f"{sr['sr_no']}은 이미 {doc['_id']}에 있습니다.", 409)
        if old:
            doc['items'].remove(old)
        row = new_item(sr)
        row['added_reason'] = body.reason if doc['phase'] == 'REVIEW' else ''
        doc['items'].append(row)
        added.append(row)
    sync_result_draft(doc, added=added)
    numbers = ', '.join(row['sr_no'] for row in added)
    await save(doc, user, 'SR 편성', (numbers + ' ' + body.reason).strip())


async def arrange(doc, sid, body, user):
    row = item(doc, sid)
    # Older review rounds marked manual skips as applied without changing the SR.
    legacy_skip = (body.action == 'remove' and doc['phase'] == 'REVIEW' and not row.get('completed')
                   and (row.get('result') or {}).get('outcome') == 'SKIPPED')
    check(not row.get('processing') and (not row['applied'] or legacy_skip)
          and not row.get('moving') and not row.get('to'), '처리가 진행됐습니다.', 409)
    sr = (await sources([sid])).get(sid)
    owner = str((sr or {}).get('assignee_id')) == str(user.id)
    allow(controls(doc, user) or owner)
    if body.action == 'remove':
        check(doc['phase'] in EDITABLE, '연결을 해제할 수 없는 회차입니다.')
        if doc['phase'] == 'REVIEW':
            allow(controls(doc, user))
        row['removed'] = True
        unlink_target(doc, sid)
        sync_result_draft(doc, removed=sid)
        await save(doc, user, 'SR 연결 해제', ' · '.join(filter(None, (row['sr_no'], body.reason))))
    else:
        check(doc['phase'] in BEFORE, '결과 작성 전까지만 변경할 수 있습니다.')
        allow(controls(doc, user))
        old = [r for r in doc['items'] if included(r) and not r.get('pre_move')]
        check(1 <= body.position <= len(old), '순서를 확인해 주세요.')
        position = old.index(row) + 1
        scheduled = moment(body.scheduled)
        if scheduled and scheduled != row['scheduled']:
            times = report_times(doc, 'PLAN')
            check(scheduled[:10] in (deployment_date(doc).isoformat(), times['end'][:10]),
                  '개별 예정 시간은 정기 배포일 또는 자정을 넘기는 회차의 종료일에 지정해 주세요.')
        details = [row['sr_no']]
        if position != body.position:
            details.append(f"순서 {position}번 → {body.position}번")
        if scheduled != row['scheduled']:
            details.append(f"예정 {row['scheduled'] or '회차 일정'} → {scheduled or '회차 일정'}")
        if body.document_note != row['document_note']:
            change = '삭제' if not body.document_note else '수정' if row['document_note'] else '입력'
            details.append('작업계획서 미연결 사유 ' + change)
        if len(details) == 1:
            return
        old.remove(row)
        old.insert(body.position - 1, row)
        doc['items'] = old + [r for r in doc['items'] if not included(r) or r.get('pre_move')]
        row.update(scheduled=scheduled, document_note=body.document_note)
        await save(doc, user, '대상 변경', ' · '.join(details))


def pending_move(doc):
    return any(r.get('moving') or r.get('incoming') for r in doc['items'])


async def transfer(doc, sid, target, reason, user):
    """Reserve the destination first. Retries resume using the persisted source/target pair."""
    row = item(doc, sid)
    check(reason and target > doc['_id'], '사유와 이후 회차를 지정해 주세요.')
    sr = (await sources([sid])).get(sid)
    allow(controls(doc, user) or str((sr or {}).get('assignee_id')) == str(user.id))
    dest = await get(target)
    existing = find(dest, sid)
    if row.get('moving') == target and not (existing and existing.get('incoming')) and (
            dest['phase'] != 'DRAFT' or blocked(sr, row)):
        # A competing destination edit won before the reservation. Keep the original SR available.
        row.pop('moving')
        await save(doc, user, '이동 취소', f"{row['sr_no']} → {target} · 대상 변경")
        raise HTTPException(409, '대상이 변경되어 이동을 취소했습니다. 원래 회차를 확인해 주세요.')
    if row.get('to') == target and existing and existing.get('from_round') == doc['_id']:
        if not existing.get('incoming'):
            return
    else:
        check(not row.get('to') and doc['phase'] != 'CANCELLED' and not row.get('processing'),
              '이미 이동했거나 처리 중입니다.', 409)
        check(not blocked(sr, row) or (existing and existing.get('incoming') and row.get('moving') == target),
              '배포 가능한 SR만 이월할 수 있습니다.')
        check(dest['phase'] == 'DRAFT', '편성 중인 이후 회차를 선택해 주세요.')
        retry = row['applied'] and row['result']['outcome'] in ('FAILED', 'ROLLBACK')
        check(retry or (not row['applied'] and doc['phase'] != 'CLOSED'), '재편성할 수 없는 결과입니다.')
        check(not existing or existing.get('removed') or
              (existing.get('incoming') and existing['from_round'] == doc['_id']),
              '목적지에 이미 편성됐습니다.', 409)
        if not row.get('moving'):
            row.update(moving=target, move_reason=reason)
            await save(doc, user, '이동 요청', f"{row['sr_no']} → {target} {reason}")
        check(row['moving'] == target, '진행 중인 이동을 먼저 완료해 주세요.', 409)
        if not existing or existing.get('removed'):
            if existing:
                dest['items'].remove(existing)
            existing = dict(new_item(sr), incoming=True, from_round=doc['_id'])
            dest['items'].append(existing)
            await save(dest, user, '이동 예약', row['sr_no'] + ' ← ' + doc['_id'])
        if not retry:
            row['pre_move'] = doc['phase'] in BEFORE
            if row['pre_move']:
                unlink_target(doc, sid)
            row.update(result={'outcome': 'MOVED', 'note': row['move_reason']}, applied=True, error='')
        row['to'] = target
        row.pop('moving')
        await save(doc, user, '재배포 편성' if retry else '이월',
                   f"{row['sr_no']} → {target} {row['move_reason']}")
    existing.pop('incoming', None)
    await save(dest, user, '이동 완료', row['sr_no'] + ' ← ' + doc['_id'])


def summary(doc):
    data = {key: doc[key] for key in ('month', 'number', 'version', 'lead_id',
                                      'lead_name', 'start', 'end', 'baseline')}
    data.update(report_times(doc, 'PLAN'))
    actual_start, actual_end = on_deployment_date(doc, *actual_times(doc))
    data.update(deployment_date=deployment_date(doc).isoformat(), actual_start=actual_start, actual_end=actual_end)
    data.update(id=doc['_id'], phase=round_phase(doc), plan_lead=PLAN_LEAD, count=sum(
        included(i) and not i.get('pre_move') for i in doc['items']),
        reports=[{'kind': r['kind'], 'edition': r['edition'], 'final': r['final']} for r in doc['reports']])
    return data


async def history_for_sr(sid, user):
    sr = await requests().find_one({'_id': oid(sid), 'deleted_at': None})
    check(sr, 'SR을 찾을 수 없습니다.', 404)
    internal = can_read(user)
    allow(internal or ('sr' in user.permissions and str(sr.get('requester_id')) == str(user.id)))
    result = []
    async for doc in rounds().find({'items.sr_id': sid}).sort('_id', 1):
        row = find(doc, sid)
        if not row or not included(row):
            continue
        if internal:
            result.append({'id': doc['_id'], 'phase': round_phase(doc), 'scheduled': row['scheduled'] or report_times(doc, 'PLAN')['start'] or deployment_date(doc).isoformat(),
                           'result': row['result'], 'removed': bool(row.get('removed')),
                           'to': row.get('to'), 'reports': summary(doc)['reports']})
        elif doc['phase'] not in ('DRAFT', 'CANCELLED') and not row.get('to'):
            plan = next((r for r in reversed(doc['reports']) if r['kind'] == 'PLAN' and r['final']), None)
            if plan:
                snap = plan['snapshot']
                agreed = next((i for i in snap['items'] if i['sr_id'] == sid), None)
                if agreed:
                    result.append({'scheduled': agreed['scheduled'] or snap['start']})
    return result if internal else result[-1:]
