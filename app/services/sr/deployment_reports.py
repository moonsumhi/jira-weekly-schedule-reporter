"""Immutable plan/result editions and their links to existing work documents."""
from copy import deepcopy

from bson import ObjectId

from app.db.mongo import MongoClientManager as M
from app.services import inspection_work_plans as work
from app.services.sr import deployment_documents as forms
from app.services.sr.deployment_categories import CATEGORY_RULES
from app.services.sr import deployment_results as results
from app.services.sr import deployments as d
from app.services.sr.deployments import allow, check
from app.services.sr.sr_service import MANAGER_ALLOWED_TARGETS, OPERATOR_ALLOWED_TARGETS, is_sr_manager


def pack(ref):
    return {**{k: ref[k] for k in ('id', 'title', 'template_title', 'version', 'work_date')},
            'assets': [a.get('name', '') for a in ref.get('linked_assets', [])]}


async def link(doc, body, user):
    allow(d.has_job(user))
    check(doc['phase'] in d.EDITABLE, '연결을 변경할 수 없는 회차입니다.')
    check(body.kind == 'RESULT' or doc['phase'] in d.BEFORE, '결과 작성 중에는 작업계획서를 변경할 수 없습니다.')
    d.oid(body.entry_id)
    ref = next((r for r in doc['links'] if r['id'] == body.entry_id), None)
    check(not ref or ref['kind'] == body.kind, '문서 종류가 다릅니다.')
    ids = list(dict.fromkeys(body.sr_ids))
    rows = [d.item(doc, sid) for sid in ids]
    check(all(not r.get('pre_move') and not r.get('moving') for r in rows), '이동 중이거나 이월된 SR입니다.')
    if not d.controls(doc, user):
        owners = await d.sources(ids)
        allow(all(str(owners.get(sid, {}).get('assignee_id')) == str(user.id) for sid in ids))
    if body.remove:
        check(ref and set(ids).issubset(ref['sr_ids']), '이미 해제된 문서입니다.', 409)
        for sid in ids:
            d.unlink_target(doc, sid, body.entry_id)
    else:
        if body.plan_id:
            check(body.kind == 'RESULT' and any(
                r['kind'] == 'PLAN' and r['id'] == body.plan_id and set(ids).issubset(r['sr_ids'])
                for r in doc['links']), '이 SR에 연결된 작업계획서를 선택해 주세요.')
        original = (await work.selected_documents([body.entry_id], kind=body.kind))[0]
        if not ref:
            ref = {**pack(original), 'kind': body.kind, 'sr_ids': [], 'plan_id': ''}
            doc['links'].append(ref)
        elif not ref['sr_ids']:
            # Only an explicit SR selection can give an old unscoped link a target.
            ref.pop('common', None)
            ref.update(pack(original))
        targets = d.link_targets(ref)
        targets.update(dict.fromkeys(ids, body.plan_id))
        d.set_link_targets(ref, targets)
    label = '작업계획서' if body.kind == 'PLAN' else '작업결과서'
    await d.save(doc, user, label + (' 연결 해제' if body.remove else ' 연결'),
                 ', '.join(row['sr_no'] for row in rows))


async def originals(doc):
    current = {}
    for kind in ('PLAN', 'RESULT'):
        ids = [r['id'] for r in doc['links'] if r['kind'] == kind]
        found = await work.document_map(ids, kind=kind, summary=forms.work_summary)
        current.update({key: {**pack(ref), 'report_data': ref['report_data']} for key, ref in found.items()})
    return current


def snapshot_item(row, kind, *, structured=True, frozen=None):
    item = {k: row.get(k, '') for k in ('sr_id', 'sr_no', 'title', 'assignee', 'assignee_id',
                                         'system', 'scheduled', 'document_note')}
    if structured:
        item.update({k: row.get(k, '') for k in ('request_type', 'impact_scope', 'reviewer_name')})
    if kind == 'RESULT':
        source = frozen or row
        item.update(result=source['result'], completed=source['completed'], status=source['status'],
                    to=row.get('to', ''), added_reason=row.get('added_reason', ''))
    return item


def snapshot(doc, kind, current, *, preserve_unassigned=False, structured=True):
    # Automatic SR completion is an administrative effect, never an edit to the signed document.
    original = next((v for v in doc['reports'] if v['kind'] == 'RESULT' and v['final']), None)
    frozen = {i['sr_id']: i for i in original['snapshot']['items']} if original else {}
    rows = []
    for r in doc['items']:
        if not d.included(r):
            continue
        if kind == 'PLAN' and (r.get('to') or r.get('blocked')):
            continue
        if kind == 'RESULT' and r.get('pre_move'):
            continue
        rows.append(snapshot_item(r, kind, structured=structured, frozen=frozen.get(r['sr_id'])))
    links = []
    ids = {r['sr_id'] for r in rows}
    for ref in doc['links']:
        if ref['kind'] != kind:
            continue
        targets = {sid: pid for sid, pid in d.link_targets(ref).items() if sid in ids}
        if not targets and not (preserve_unassigned and ref.get('common')):
            continue
        latest = current.get(ref['id'])
        frozen = {**ref, **(latest or {}), 'unavailable': not latest}
        if not structured:
            frozen.pop('report_data', None)
        d.set_link_targets(frozen, targets)
        links.append(frozen)
    data = d.report_times(doc, kind)
    if kind == 'PLAN':
        data['lead_name'] = d.PLAN_LEAD
    else:
        data['baseline'] = doc['baseline']
    return {**data, 'items': rows, 'links': links}


def current_format(doc, report):
    # 이전 양식은 권한 위임 계정까지 저장했다. 초안과 변경 비교에만 새 양식을 적용한다.
    saved = report['snapshot']
    if not report['final']:
        # Legacy drafts could contain an arbitrary date or a separate execution interval.
        saved = saved.copy()
        started, ended = saved.pop('started', ''), saved.pop('ended', '')
        if started and ended and report['kind'] == 'RESULT':
            saved.update(start=started, end=ended)
        saved['start'], saved['end'] = d.on_deployment_date(doc, saved['start'], saved['end'])
    if 'lead_id' not in saved:
        return saved
    data = {k: v for k, v in saved.items() if k not in ('lead_id', 'lead_name')}
    if report['kind'] == 'PLAN':
        data['lead_name'] = d.PLAN_LEAD
    return data


def latest(doc, kind):
    return next((r for r in reversed(doc['reports']) if r['kind'] == kind), None)


def is_current(doc, report, originals):
    # Keep pre-existing signed plans valid without copying unassigned links to new editions.
    legacy = report['final'] and any(ref.get('common') for ref in report['snapshot']['links'])
    return current_format(doc, report) == snapshot(doc, report['kind'], originals, preserve_unassigned=legacy,
                                              structured=bool(report.get('structured') or not report['final']))


def update_notes(report, notes):
    keys = {'writer', 'date'}
    workers = report.get('worker_ids', {})
    for row in report['snapshot']['items']:
        keys.update(field + row['sr_id'] for field in forms.ROW_FIELDS[report['kind']])
    common = forms.SYSTEM_FIELDS if report['kind'] == 'PLAN' else forms.RESULT_SYSTEM_FIELDS
    for scope, members in forms.plan_groups(report['snapshot']['items'], {**report['notes'], **notes}):
        keys.update(field + scope for field in common)
        if report['kind'] == 'PLAN':
            # When a second SR joins, the worker field moves from the SR to the system.
            target = 'workers' + scope
            if len(members) > 1 and target not in workers:
                selected = ['workers' + sid for sid in members if 'workers' + sid in workers]
                if len(selected) == 1:
                    source = selected[0]
                    workers[target] = workers.pop(source)
                    report['notes'][target] = report['notes'].pop(source)
                    keys.discard(source)
    report['notes'] = {k: notes.get(k, report['notes'].get(k, '')).strip() for k in keys
                       if k in notes or k in report['notes']}
    report['worker_ids'] = {k: ids for k, ids in workers.items() if k in report['notes']}


def worker_label(account):
    name = ' '.join((account.get('full_name') or '').split())
    team = ' '.join((account.get('team') or '').split())
    return f'({team}) {name}' if team and name else name


async def default_worker_labels(snap):
    """Resolve assigned accounts by ID and unambiguous name-only workers in one lookup."""
    ids = {ObjectId(i['assignee_id']) for i in snap['items'] if ObjectId.is_valid(i.get('assignee_id'))}
    linked = {ref['id']: (ref.get('report_data', {}).get('workers') or '').splitlines()
              for ref in snap['links'] if not ref.get('unavailable')}
    names = {i['assignee'] for i in snap['items'] if not i.get('assignee_id') and i.get('assignee')}
    names.update(line.strip() for lines in linked.values() for line in lines if not line.startswith('('))
    if not ids and not names:
        return {}
    query = {'is_blocked': {'$ne': True},
             '$or': [{'_id': {'$in': list(ids)}}, {'full_name': {'$in': list(names)}}]}
    by_id, by_name = {}, {}
    async for account in M.get_users_collection().find(query, {'full_name': 1, 'team': 1}):
        label = worker_label(account)
        if not label:
            continue
        by_id[str(account['_id'])] = label
        name = account['full_name']
        if name in names:
            by_name[name] = name if name in by_name else label
    assigned = {}
    for item in snap['items']:
        uid = item.get('assignee_id')
        label = by_id.get(uid) if uid else by_name.get(item.get('assignee'))
        if label:
            assigned[item['sr_id']] = label
    documents = {key: forms.unique(by_name.get(line.strip(), line) for line in lines)
                 for key, lines in linked.items() if lines}
    return {'assigned': assigned, 'documents': documents}


def update_excluded_images(report, updates):
    # Keep exclusions separate from the original snapshot used for change detection.
    if not updates and not report.get('excluded_images'):
        return
    available = forms.linked_images(report['snapshot'])
    for key, sources in updates.items():
        check(key in available and set(sources).issubset(available[key]),
              '작업결과서에 연결된 이미지를 확인해 주세요.')
    requested = {**report.get('excluded_images', {}), **updates}
    # Refreshes and new editions retain only exclusions that still apply.
    report['excluded_images'] = {}
    for key, sources in requested.items():
        selected = set(sources)
        kept = [src for src in available.get(key, ()) if src in selected]
        if kept:
            report['excluded_images'][key] = kept


async def update_fields(report, body):
    """Store editable account IDs alongside the display names used in this edition."""
    notes = body.notes or {}
    for key, value in notes.items():
        if key.startswith('workers'):
            check(value == report['notes'].get(key, ''), '작업자는 백오피스 사용자 목록에서 선택해 주세요.')
    update_notes(report, notes)
    update_excluded_images(report, body.excluded_images)
    if not body.worker_ids:
        return

    items = report['snapshot']['items']
    if report['kind'] == 'PLAN':
        fields = {'workers' + scope for scope, _ in forms.plan_groups(items, report['notes'])}
    else:
        fields = {'workers' + row['sr_id'] for row in items}
    check(body.worker_ids.keys() <= fields, '배포 대상이 변경되었습니다. 작업자를 다시 선택해 주세요.')
    ids = {d.oid(uid) for selected in body.worker_ids.values() for uid in selected or []}
    names = {}
    if ids:
        query = {'_id': {'$in': list(ids)}, 'is_blocked': {'$ne': True}}
        async for account in M.get_users_collection().find(query, {'full_name': 1, 'team': 1}):
            label = worker_label(account)
            if label:
                names[str(account['_id'])] = label
        check(len(names) == len(ids), '선택할 수 없는 작업자가 있습니다. 목록에서 다시 선택해 주세요.')
    for key, selected in body.worker_ids.items():
        if selected is None:  # Restore the linked document or SR default.
            report['worker_ids'].pop(key, None)
            report['notes'].pop(key, None)
            continue
        ordered = list(dict.fromkeys(uid.lower() for uid in selected))
        text = '\n'.join(names[uid] for uid in ordered)
        check(len(text) <= 5000, '작업자 목록이 5,000자를 초과했습니다.')
        report['worker_ids'][key] = ordered
        report['notes'][key] = text or '—'


def copy_plan_workers(doc, report):
    """Start each result SR with the selection for its system in the signed plan."""
    plan = next((p for p in doc['reports'] if p['kind'] == 'PLAN' and p['edition'] == doc['baseline']), None)
    if not plan or not plan.get('worker_ids'):
        return
    for scope, ids in forms.plan_groups(plan['snapshot']['items'], plan['notes']):
        key = 'workers' + scope
        if key in plan['worker_ids']:
            for sid in ids:
                report['worker_ids']['workers' + sid] = plan['worker_ids'][key].copy()
                report['notes']['workers' + sid] = plan['notes'][key]


def validate(doc, report):
    data = report['snapshot']
    if report['kind'] == 'PLAN':
        check(data['start'] and data['end'] and data['items'], '일정과 배포 대상을 확인해 주세요.')
        for item in data['items']:
            linked = any(item['sr_id'] in ref['sr_ids'] and not ref['unavailable'] for ref in data['links'])
            check(linked or item['document_note'], item['sr_no'] + ' · 작업계획서 또는 미연결 사유를 확인해 주세요.')
    else:
        baseline = next((r for r in doc['reports'] if r['kind'] == 'PLAN'
                         and r['edition'] == doc['baseline'] and r['final']), None)
        accounted = {i['sr_id'] for i in data['items']}
        accounted.update(r['sr_id'] for r in doc['items'] if r.get('removed'))
        check(baseline and all(i['sr_id'] in accounted for i in baseline['snapshot']['items']),
              '기준 계획에 있는 SR의 결과가 누락되었습니다.')
        for item in data['items']:
            row = d.item(doc, item['sr_id'])
            # A request started by the former manual interface may still be running during an upgrade.
            op = row.get('processing')
            check(not op or row.get('error') or d.now().timestamp() - op.get('attempt', 0) > 90,
                  row['sr_no'] + ' · 이전 요청이 처리 중입니다. 잠시 후 다시 확인해 주세요.', 409)


def bind_plan(doc, current):
    # 결과서 초안과 동일한 버전으로 기준 계획을 저장한다.
    plan = latest(doc, 'PLAN')
    check(doc['phase'] == 'PLANNED' and plan and plan['final'], '배포계획서를 먼저 확정해 주세요.')
    check(not d.pending_move(doc), '이동 중인 SR을 먼저 처리해 주세요.', 409)
    check(is_current(doc, plan, current), '계획이 변경되었습니다. 개정 후 확정해 주세요.', 409)
    for row in doc['items']:
        if row.get('blocked') and not row.get('to'):
            row['removed'] = True
    doc.update(phase='REVIEW', baseline=plan['edition'])


FIELD_NAMES = {
    'date': '보고일', 'writer': '작성 부서·작성자', 'category': '구분', 'service': '서비스명',
    'summary': '설명', 'workers': '작업자', 'slot': '작업 시간', 'detail': '세부사항',
    'before': '작업 전', 'after': '작업 후', 'reviewer': '확인 담당자', 'check': '확인 결과',
}


def field_changes(report, previous, workers, excluded):
    """Only record field names and SR numbers, never the edited text or images."""
    notes = report['notes']
    items = report['snapshot']['items']
    numbers = {i['sr_id']: i['sr_no'] for i in items}
    changes = []

    def compare(fields, scope='', ids=()):
        labels = []
        for name in fields:
            key = name + scope
            if (previous.get(key, '') != notes.get(key, '') or
                    workers.get(key) != report['worker_ids'].get(key)):
                labels.append(FIELD_NAMES[name])
            if excluded.get(key) != report.get('excluded_images', {}).get(key):
                labels.append(FIELD_NAMES[name] + ' 이미지')
        if labels:
            prefix = ', '.join(numbers[sid] for sid in ids)
            changes.append((prefix + ' · ' if ids else '') + ', '.join(labels))

    compare(('date', 'writer'))
    for sid in numbers:
        compare(forms.ROW_FIELDS[report['kind']], sid, [sid])
    common = forms.SYSTEM_FIELDS if report['kind'] == 'PLAN' else forms.RESULT_SYSTEM_FIELDS
    for scope, ids in forms.plan_groups(items, {**previous, **notes}):
        if scope not in numbers:
            compare(common, scope, ids)
    return changes


def source_changes(before, after):
    changes = []
    if any(before.get(key) != after.get(key) for key in ('start', 'end')):
        changes.append('배포 일정 변경')
    old = {i['sr_id']: i for i in before['items']}
    new = {i['sr_id']: i for i in after['items']}
    for sid, row in old.items():
        if sid not in new:
            changes.append(row['sr_no'] + ' 제외')
        elif row != new[sid]:
            changes.append(row['sr_no'] + ' 정보 변경')
    for sid, row in new.items():
        if sid not in old:
            changes.append(row['sr_no'] + ' 추가')
    if [s for s in old if s in new] != [s for s in new if s in old]:
        changes.append('배포 순서 변경')
    if before['links'] != after['links']:
        changes.append('연결된 작업 문서 변경')
    return changes


async def report(doc, body, user):
    kind = body.kind
    is_plan = kind == 'PLAN'
    if body.excluded_images:
        allow(d.has_job(user))
        check(not is_plan, '작업결과서 이미지는 배포결과서에서만 제외할 수 있습니다.')
    check(not doc.get('completion'), 'SR 자동 처리 중입니다. 잠시 후 다시 확인해 주세요.', 409)
    check(doc['phase'] in (d.BEFORE if is_plan else ('PLANNED', 'REVIEW', 'CLOSED')), '현재 단계에서 작성할 수 없습니다.')
    check(not d.pending_move(doc), '이동 중인 SR을 먼저 처리해 주세요.', 409)
    prev = latest(doc, kind)
    if (prev and prev['final']) or body.action == 'confirm' or doc['phase'] == 'CLOSED':
        allow(is_sr_manager(user))
    if doc['phase'] != 'CLOSED':
        await d.live_items(doc)
    sources = await originals(doc)
    if not is_plan and doc['phase'] == 'PLANNED':
        bind_plan(doc, sources)
    data = snapshot(doc, kind, sources)
    title = '배포계획서' if is_plan else '배포결과서'
    changes = []
    if body.action == 'draft':
        check(not prev or prev['final'], '작성 중인 초안이 있습니다.', 409)
        check(not prev or body.reason, '개정 사유를 입력해 주세요.')
        edition = prev['edition'] + 1 if prev else 1
        current = {'kind': kind, 'edition': edition, 'final': False, 'structured': True,
                   'notes': deepcopy(prev['notes']) if prev else {}, 'snapshot': data,
                   'worker_ids': deepcopy(prev.get('worker_ids', {})) if prev else {},
                   'reason': body.reason, 'author': '', 'confirmed': ''}
        if not is_plan and not prev:
            copy_plan_workers(doc, current)
        if prev and prev.get('excluded_images'):
            current['excluded_images'] = deepcopy(prev['excluded_images'])
        current['notes'].update(date=d.kst(d.now())[:10], writer=forms.unique([user.team, user.full_name or user.email], ' '))
        await update_fields(current, body)
        doc['reports'].append(current)
        action = '개정' if prev else '초안 생성'
    else:
        check(prev and not prev['final'], '변경할 수 있는 초안이 없습니다.', 409)
        current = prev
        # Pending selections are keyed to the draft the user saw before refreshing.
        current['snapshot'] = current_format(doc, current)
        notes = current['notes'].copy()
        workers = current.get('worker_ids', {}).copy()
        excluded = current.get('excluded_images', {})
        await update_fields(current, body)
        changes = field_changes(current, notes, workers, excluded)
        if body.action == 'refresh':
            changes.extend(source_changes(current['snapshot'], data))
            current['snapshot'] = data
            current['structured'] = True
            update_notes(current, {})
            update_excluded_images(current, {})
        action = '자료 갱신' if body.action == 'refresh' else '저장'
        if body.action == 'confirm':
            check(data == current['snapshot'], '자료가 바뀌었습니다. 최신 내용을 불러와 검토해 주세요.', 409)
            validate(doc, current)
            # 확정 당시의 목적은 원본에 남긴다.
            current['notes']['purpose'] = forms.PURPOSE[kind]
            # Freeze display labels separately from the source snapshot used for change detection.
            current['worker_labels'] = await default_worker_labels(current['snapshot'])
            _, rows = forms.report_rows(doc, current)
            current['categories'] = {r.get('scope', r['item']['sr_id']): r['category'] for r in rows}
            current['structured'] = True
            current.update(final=True, author=user.full_name or user.email, confirmed=d.kst(d.now()))
            if not is_plan and doc['phase'] == 'REVIEW':
                results.prepare(doc, current['confirmed'], user)
            doc['phase'] = 'PLANNED' if is_plan else 'CLOSED'
            action = '확정'
    await d.save(doc, user, title + ' ' + action, f"{current['edition']}판 {current['reason']}", changes=changes)
    if doc.get('completion'):
        await results.run(doc)


async def cancel(doc, body, user):
    allow(is_sr_manager(user))
    check(not d.pending_move(doc), '진행 중인 이동을 먼저 마쳐 주세요.', 409)
    check(doc['phase'] in d.BEFORE and body.reason, '결과 작성 전 회차만 사유와 함께 취소할 수 있습니다.')
    doc['phase'] = 'CANCELLED'
    await d.save(doc, user, '회차 취소', body.reason)


def filename(doc, report, extension='hwpx'):
    year, month = doc['month'].split('-')
    label = '계획서' if report['kind'] == 'PLAN' else '결과서'
    state = '확정' if report['final'] else '초안'
    return f"{year}년 {int(month)}월 {doc['number']}차 정기 서비스 배포 {label} ({report['edition']}판 {state}).{extension}"


async def present(doc, report, user, *, inline=False):
    visible = deepcopy(report)
    if not visible['final']:
        # 이전 양식의 초안에서도 현재 편집 가능한 항목만 제공한다.
        visible['snapshot'] = current_format(doc, visible)
        update_notes(visible, {})
    else:
        # 원본을 유지하면서 기존 확정본의 조회·출력에도 문서별 최신 목적을 표시한다.
        visible['notes']['purpose'] = forms.PURPOSE[visible['kind']]
        if visible['kind'] == 'RESULT':
            for key in ('opinion', 'incidents', 'followup'):
                visible['notes'].pop(key, None)
    job = d.has_job(user)
    if not job:
        visible['snapshot']['links'] = []
        visible.pop('excluded_images', None)
    if not visible['final']:
        visible['worker_labels'] = await default_worker_labels(visible['snapshot'])
    visible['pages'], visible['defaults'], visible['systems'] = forms.render_report(doc, visible, inline=inline)
    visible.pop('categories', None)
    visible.pop('worker_labels', None)
    if inline and not report['final']:
        visible['category_rules'] = CATEGORY_RULES
    visible['filename'] = filename(doc, report)
    return visible


async def detail(doc, user):
    # 해제 이력은 변경 이력에만 남긴다. 이동 대기 항목은 재시도를 위해 유지한다.
    doc = {**doc, 'items': [row.copy() for row in doc['items'] if not row.get('removed')]}
    if doc['phase'] not in ('CLOSED', 'CANCELLED'):
        records = await d.live_items(doc)
    else:
        # The target table follows the original SR even after the reports have been signed.
        records = await d.sources([r['sr_id'] for r in doc['items']])
        for row in doc['items']:
            sr = records.get(row['sr_id'])
            if sr and not sr.get('deleted_at'):
                row['status'] = sr['status']
                row.setdefault('requester_name', sr.get('requester_name') or '')
    current = await originals(doc)
    data = {**doc, **d.summary(doc), 'reports': [], 'can_control': d.controls(doc, user)}
    data.pop('_id')
    data.pop('active', None)
    if not user.is_admin:
        data['status_targets'] = sorted(MANAGER_ALLOWED_TARGETS if is_sr_manager(user) else OPERATOR_ALLOWED_TARGETS)
    data['completion_count'] = len(results.targets(doc))
    pending = data.pop('completion', {}).get('jobs', {})
    data['completion_pending'] = len(pending)
    for row in data['items']:
        sr = records.get(row['sr_id'])
        row['status_read_only'] = bool(not sr or sr.get('deleted_at') or sr['status'] == 'DRAFT'
                                       or row.get('processing') or row['sr_id'] in pending)
        if row.get('processing'):
            row['processing'] = {k: row['processing'][k] for k in ('actor', 'complete', 'pm')}
    data['links'] = [{**ref, 'current': current.get(ref['id'])} for ref in doc['links'] if ref['sr_ids']]
    for report in doc['reports']:
        visible = await present(doc, report, user, inline=True)
        kind = report['kind']
        if not report['final'] or (kind == 'PLAN' and doc['phase'] == 'PLANNED'):
            visible['stale'] = not is_current(doc, report, current)
        data['reports'].append(visible)
    plan = latest(data, 'PLAN')
    data['can_record_results'] = doc['phase'] == 'REVIEW' or (
        doc['phase'] == 'PLANNED' and bool(plan and plan['final'] and not plan['stale']) and not d.pending_move(doc))
    if not d.has_job(user):
        data['links'] = []
    return data
