"""Service deployment reports. The preview, print view, Hancom and Markdown exports share the same tables."""
import re
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256

from app.services import inspection_work_plans as work
from app.services.sr.deployment_categories import SERVICE_PRIORITIES, service_category
from app.services.sr.deployment_markdown import PM_IMAGE
from app.services.sr.deployments import deployment_date

PURPOSE = {
    'PLAN': '오류가 발생 되거나 발생 가능성이 있는 기능\n서비스 기능이나 성능 향상 등의 개선',
    'RESULT': '정기 배포 결과를 서비스 담당자와 공유하여 배포 후 발생할 수 있는 장애 및 신규 기능 관련 오류에 신속히 대응하고자 함',
}
TYPES = {'IMPROVEMENT': '개선', 'BUG_FIX': '버그', 'DATA_REQUEST': '데이터', 'PERMISSION': '권한',
         'CONFIG_CHANGE': '설정', 'SERVER_INFRA': '인프라', 'SECURITY': '보안', 'FIREWALL': '방화벽',
         'BACKOFFICE_EAA': '계정', 'ETC': '기타'}
OUTCOMES = {'SUCCESS': '성공', 'FAILED': '실패', 'ROLLBACK': '원복', 'MOVED': '이월', 'SKIPPED': '미실시'}
SHARED = ('category', 'service', 'summary', 'workers')
ROW_FIELDS = {'PLAN': (*SHARED, 'slot', 'detail'), 'RESULT': (*SHARED, 'reviewer', 'check', 'before', 'after')}
SYSTEM_FIELDS = ('category', 'service', 'workers', 'slot')
RESULT_SYSTEM_FIELDS = ('category', 'service', 'reviewer', 'check')
_INLINE_IMAGE = re.compile(r'!\[(?:\\.|[^\]\\])*\]\(\s*(<[^>\n]+>|[^\s)]+)(?:\s+["\'][^)\n]*["\'])?\s*\)')
_WORK_IMAGE = re.compile(r'/api/uploads/(?:form_entries|work_documents/images)/[\w/-]+\.(?:png|jpe?g|bmp|webp|gif)', re.I)


def unique(lines, sep='\n'):
    return sep.join(dict.fromkeys(s.strip() for s in lines if isinstance(s, str) and s.strip()))


def _work_photos(row, label):
    # The comparison editor moves paired photo fields into Markdown as ![사진](<url>).
    values = row.get(label + ' 사진') or []
    sources = values if isinstance(values, list) else [values]
    content = row.get(label)
    if isinstance(content, str):
        sources = sources + _INLINE_IMAGE.findall(content)
    for src in sources:
        if not isinstance(src, str):
            continue
        src = src.strip()
        if src.startswith('<') and src.endswith('>'):
            src = src[1:-1]
        if PM_IMAGE.fullmatch(src) or _WORK_IMAGE.fullmatch(src):
            yield src


def work_summary(doc, template):
    """Select report fields only. Never copy the full form, contact details or signatures."""
    data = doc.get('data') or {}

    def rows(section):
        value = data.get(section, [])
        return [r for r in (value if isinstance(value, list) else [value]) if isinstance(r, dict)]

    def text(value):
        if not isinstance(value, str):
            return ''
        return _INLINE_IMAGE.sub('', value).strip()

    basic = next(iter(rows('기본 정보')), {})
    workers = []
    for row in rows('작업자 정보'):
        name, company = text(row.get('성함/직책')), text(row.get('회사명'))
        if name:
            workers.append(f'({company}) {name}' if company else name)
    fields = {'workers': unique(workers), 'service': text(basic.get('서비스 명'))}
    if work.is_work_result(template):
        results = rows('작업 결과')
        for key, label in [('before', '작업 전'), ('after', '작업 후')]:
            fields[key] = unique(text(row.get(label)) for row in results)
            photos = (src for row in results for src in _work_photos(row, label))
            fields[key + '_images'] = list(dict.fromkeys(photos))
    else:
        fields['detail'] = unique(text(r.get('세부 작업 내용')) or text(r.get('제목'))
                                  for group in ('개발 내용', '세부 작업 내용') for r in rows(group))
        fields['start'] = text(basic.get('작업 기간 (시작)'))
        fields['end'] = text(basic.get('작업 기간 (종료)'))
    return {**work.plan_summary(doc, template), 'report_data': {k: v for k, v in fields.items() if v}}


def period(start, end, *, short=False):
    if not start:
        return '미정'
    try:
        a = datetime.fromisoformat(start)
        b = datetime.fromisoformat(end) if end else None
    except ValueError:
        return unique([start, end], ' ~ ')
    date = a.strftime('%Y. %m. %d.') + '(' + '월화수목금토일'[a.weekday()] + ') '
    span = a.strftime('%H:%M')
    if b:
        span += ' – ' + b.strftime('%H:%M' if a.date() == b.date() else '%m. %d. %H:%M')
    if short:
        return span
    minutes = int((b - a).total_seconds() / 60) if b and b.tzinfo == a.tzinfo else 0
    if minutes <= 0:
        return date + span
    hours, minutes = divmod(minutes, 60)
    duration = []
    if hours:
        duration.append(f'{hours}시간')
    if minutes:
        duration.append(f'{minutes}분')
    return f"{date}{span} (약 {' '.join(duration)} 소요)"


@dataclass
class Editable:
    """Keep the printable text separate from the fields and literal text in a draft."""
    text: str
    parts: list[str | dict[str, str]]
    markdown: list[dict[str, str]] | None = None
    images: list[str] | None = None


def field(row, name, fallback=''):
    return {'key': name + row.get('scope', row['item']['sr_id']), 'fallback': fallback}


def cell(row, name, fallback=''):
    return Editable(row[name] or fallback, [field(row, name, fallback)])


def prose(row, name, suffix=''):
    """One editable paragraph with a display-only prefix and read-only result notes."""
    text = row[name]
    marker = '· ' if name == 'detail' else '- '
    parts = [{**field(row, name), 'prefix': marker}]
    if suffix:
        parts.append(suffix)
    prefix = marker
    if not text.strip() or re.match(r'^(?:[·•ㆍ]|!\[|(?:[-*+]|\d+[.)])\s)', text.lstrip()):
        prefix = ''
    segment = {'text': text, 'prefix': prefix}
    if name != 'summary':
        segment['field'] = name
    if suffix:
        segment['suffix'] = suffix
    return Editable(prefix + text + suffix, parts, [segment] if text or suffix else [])


def table(headers, widths, rows, *, merges=(), style=''):
    values = []
    block = dict(type='table', rows=values, widths=widths, merges=merges, style=style)
    for i, row in enumerate([headers, *rows]):
        values.append([v.text if isinstance(v, Editable) else v for v in row])
        for j, value in enumerate(row):
            if isinstance(value, Editable):
                block.setdefault('edits', {}).setdefault(i, {})[j] = value.parts
                if value.markdown:
                    block.setdefault('markdown', {}).setdefault(i, {})[j] = value.markdown
                if value.images:
                    block.setdefault('images', {}).setdefault(i, {})[j] = value.images
    return block


def line(kind, text, **options):
    return {'type': kind, 'text': text, **options}


def priority_page():
    # Reference appendix only. It does not modify operational SR priorities.
    return [
        line('attachment', '붙임 1.  데이터운영팀 SR(Service Request) 우선순위 점수 표'),
        line('label', '· (작업 요인별 우선순위)'),
        table(['분류', '설명', '점수'], [26, 65, 9], [
            ['법, 시행령, 시행규칙,\n행정규칙(고시)', '법 적용 시기까지 잔여기간 3개월 이하', '100'],
            ['', '법 적용 시기까지 잔여기간 3개월 이상', '80'],
            ['인증, 재인증', '(재)인증 시기까지 잔여기간 3개월 이하', '90'],
            ['', '(재)인증 시기까지 잔여기간 3개월 이상', '70'],
            ['오류 유형', '외부사용자의 포털 작업처리 불가', '100'],
            ['', '내부사용자의 업무진행 불가', '100'],
            ['', '보안 결함', '100'],
            ['', '업무진행은 가능(일부 제약 발생)', '85'],
            ['', '업무진행 가능', '70'],
            ['기능 개선 (추가)', '기능 개선은 요청자와 담당자, 관련자 간 협의하여 우선순위 부여', '50'],
            ['사용자 편의성 개선', '기능에 문제는 없지만 사용에 불편함', '40'],
        ], merges=[(1, 0, 2, 1), (3, 0, 2, 1), (5, 0, 5, 1)], style='scores'),
        line('label', '· (서비스 기능별 우선순위)'),
        table(['분류', '', '대상 서비스', '점수'], [14, 20, 57, 9],
              [row[:4] for row in SERVICE_PRIORITIES],
              merges=[(0, 0, 1, 2), (1, 0, 7, 1), (1, 1, 3, 1), (1, 3, 3, 1),
                      (5, 1, 2, 1), (8, 0, 5, 1), (8, 1, 2, 1)], style='scores'),
        line('note', '※ 점수가 동일할 경우 작업 기한에 따른 우선순위 변경'),
    ]


def plan_groups(items, notes):
    """Group by the recorded system, independent of display edits and SR order."""
    groups = {}
    for item in items:
        system = (item.get('system') or '').strip().casefold()
        # 시스템이 없는 서로 다른 요청을 한 작업으로 합치지 않는다.
        groups.setdefault((system, '' if system else item['sr_id']), []).append(item['sr_id'])
    for (system, _), ids in groups.items():
        # 단일 SR은 기존 편집 키를 유지한다. 공통 항목은 첫 SR을 바꿔도 같은 키를 쓴다.
        scope = 'system' + sha256(system.encode()).hexdigest()[:24]
        if len(ids) == 1 and not any(name + scope in notes for name in (*SYSTEM_FIELDS, *RESULT_SYSTEM_FIELDS)):
            scope = ids[0]
        yield scope, ids


def linked_images(snap):
    """Keep the original order within each SR and side, even for a shared work result."""
    images = {}
    for link in snap['links']:
        if link['unavailable']:
            continue
        for side in ('before', 'after'):
            sources = link.get('report_data', {}).get(side + '_images', [])
            if sources:
                for sid in link['sr_ids']:
                    images.setdefault(side + sid, {}).update(dict.fromkeys(sources))
    return {key: list(sources) for key, sources in images.items()}


def service_rows(report, baseline):
    snap = report['snapshot']
    labels = report.get('worker_labels', {})
    assigned = labels.get('assigned', {})
    documents = labels.get('documents', {})
    previous = baseline['notes'] if baseline else {}
    scopes = {}
    if baseline:
        for scope, ids in plan_groups(baseline['snapshot']['items'], previous):
            scopes.update(dict.fromkeys(ids, scope))
    by_sr = {}
    photos = linked_images(snap)
    excluded = report.get('excluded_images', {})
    for link in snap['links']:
        if link['unavailable']:
            continue
        data = link.get('report_data', {})
        if link['id'] in documents:
            data = {**data, 'workers': documents[link['id']]}
        for sid in link['sr_ids']:
            by_sr.setdefault(sid, []).append(data)
    for item in snap['items']:
        sid = item['sr_id']
        docs = by_sr.get(sid, [])
        category = ''
        # 붙임 기준을 도입하기 전 확정된 판본만 당시의 영향 범위 표기를 재현한다.
        if report['final'] and 'categories' not in report:
            category = {'EXTERNAL_SERVICE': '대외 서비스', 'EXTERNAL_USERS': '대국민 포털',
                        'PERSONAL': '내부서비스', 'DEPARTMENT': '내부서비스'}.get(item.get('impact_scope'), '')
        kind = TYPES.get(item.get('request_type'))
        title = item['title']
        if kind and not title.startswith('('):
            title = f'({kind}) {title}'
        slot = item['scheduled']
        schedule = next((d for d in docs if d.get('start')), {})
        start = schedule.get('start') or snap['start']
        end = schedule.get('end') if schedule else snap['end']
        defaults = {
            'category': category, 'service': (item.get('system') or '').strip() or unique(d.get('service') for d in docs),
            'summary': title, 'workers': unique(d.get('workers') for d in docs) or assigned.get(sid, item['assignee']),
            'slot': period(slot or start, '' if slot else end, short=True),
            'detail': unique(d.get('detail') for d in docs),
            'reviewer': item.get('reviewer_name', ''), 'check': '',
            'before': unique(d.get('before') for d in docs),
            'after': unique(d.get('after') for d in docs),
        }
        for field in SHARED:
            if field != 'workers' or not defaults[field]:
                defaults[field] = (previous.get(field + scopes.get(sid, sid))
                                   or previous.get(field + sid) or defaults[field])
        values = {field: report['notes'].get(field + sid) or defaults[field] for field in ROW_FIELDS[report['kind']]}
        images = [[src for src in photos.get(key, ()) if src not in excluded.get(key, ())]
                  for key in ('before' + sid, 'after' + sid)]
        yield {**values, 'item': item, 'images': images, 'defaults': defaults}


def system_rows(rows, notes, result):
    by_id = {r['item']['sr_id']: r for r in rows}
    for scope, ids in plan_groups((r['item'] for r in rows), notes):
        members = [by_id[sid] for sid in ids]
        first = members[0]
        if scope == ids[0]:
            yield {**first, 'scope': scope, 'members': members}
            continue
        # 기존 SR별 입력은 서비스 공통값을 따로 저장하기 전까지 기본값으로 보존한다.
        fields = RESULT_SYSTEM_FIELDS if result else SYSTEM_FIELDS
        defaults = {name: unique(text for row in members for text in row[name].splitlines())
                    for name in fields if name not in ('service', 'reviewer', 'check')}
        names = [notes.get('service' + sid) for sid in ids if notes.get('service' + sid)]
        defaults['service'] = (unique(names) if result else next(iter(names), '')) or first['service']
        if result:
            defaults['check'] = unique(row['check'] for row in members)
            reviewers = unique((notes.get('reviewer' + sid) for sid in ids), ', ')
            defaults['reviewer'] = reviewers or next((row['reviewer'] for row in members if row['reviewer']), '')
        values = {name: notes.get(name + scope) or defaults[name] for name in fields}
        yield {**values, 'scope': scope, 'item': first['item'], 'members': members, 'defaults': defaults}


def plan_content(row, *, detail=False):
    texts, parts, markdown = [], [], []
    for member in row['members']:
        for name in (('summary', 'detail') if detail else ('summary',)):
            paragraph = prose(member, name)
            if parts:
                parts.append('\n')
            parts.extend(paragraph.parts)
            if name == 'detail' and member[name].strip() == member['summary'].strip():
                continue
            if paragraph.text.strip():
                texts.append(paragraph.text)
                markdown.extend(paragraph.markdown)
    return Editable('\n'.join(texts), parts, markdown)


def service_table(rows, result, *, legacy=False):
    header = ['No.', '구분', '서비스', '설명']
    widths = [6, 16, 29, 49]
    if result:
        header.append('작업자')
        widths = [6, 13, 22, 39, 20] if legacy else [6, 13, 22, 36, 23]
    entries, merges = [], []
    for i, row in enumerate(rows, 1):
        shared = [str(i), cell(row, 'category', '—'), cell(row, 'service', '시스템 미지정')]
        if not result:
            entries.append([*shared, plan_content(row)])
            continue
        # SR별 작업자 기록은 유지하고 대상 표에서만 서비스 단위로 모은다.
        count = len(row['members'])
        if count > 1:
            merges.extend((len(entries) + 1, col, count, 1) for col in (0, 1, 2, 4))
            names = unique(name for member in row['members'] for name in member['workers'].splitlines()
                           if name.strip() != '—')
            workers = Editable(names or '—', [field(row, 'workers', '—')])
        else:
            workers = cell(row['members'][0], 'workers', '—')
        for index, member in enumerate(row['members']):
            suffix = result_status(member['item'])
            columns = shared if not index else ['', '', '']
            entries.append([*columns, prose(member, 'summary', suffix), workers if not index else ''])
    return table(header, widths, entries, merges=merges, style='services')


def plan_sections(first, rows, snap, notes):
    first.append(line('label', '○ (담당자별 역할)'))
    roles, merges = [], [(0, 2, 1, 2)]
    if snap['lead_name']:
        roles.append(['총괄 담당자', '정보시스템 서비스 배포 총괄 관리', snap['lead_name'], ''])
        merges.append((1, 2, 1, 2))
    start = len(roles) + 1
    if len(rows) > 1:
        merges.extend([(start, c, len(rows), 1) for c in (0, 1)])
    details = []
    for i, row in enumerate(rows):
        service = cell(row, 'service', '시스템 미지정')
        roles.append(['' if i else '업무 담당자', '' if i else '서비스 배포 수행\n수정사항 반영 확인',
                      service, cell(row, 'workers', '—')])
        details.append([
            Editable(f"{service.text}\n({row['slot']})",
                     [*service.parts, '\n(', field(row, 'slot'), ')']),
            plan_content(row, detail=True),
            cell(row, 'workers', '—'),
        ])
    first.append(table(['구분', '역할 및 세부사항', '담당자', ''], [19, 32, 26, 23], roles, merges=merges, style='roles'))
    second = [line('heading', '❏ 서비스 배포 상세'), line('label', '○ (주요 작업 요약)'),
              table(['항목', '세부사항', '작업자'], [27, 50, 23], details, style='tasks')]
    # 이전 양식으로 확정한 판본을 재출력할 때만 당시 표를 보존한다.
    if notes.get('impact'):
        extra = [('prepare', '사전 준비'), ('impact', '서비스 영향'), ('verify', '검증 방법'), ('rollback', '원복 조건과 절차')]
        second.append(line('label', '○ (배포 절차 및 영향)'))
        second.append(table(['구분', '세부사항'], [26, 74],
                            [[label, notes.get(key) or '—'] for key, label in extra if key != 'prepare' or notes.get(key)]))
    return second


def result_status(item):
    actual = item.get('result') or {}
    status = OUTCOMES.get(actual.get('outcome'), '')
    if actual.get('at'):
        status += ' ' + actual['at'][11:16]
    description = unique([status, actual.get('note')], ' · ')
    extra = ['※ ' + description] if description else []
    if item.get('added_reason'):
        extra.append('계획 외 추가 · ' + item['added_reason'])
    if item.get('to'):
        extra.append('이동 회차 · ' + item['to'])
    if actual.get('recovery'):
        extra.append('복구 · ' + actual['recovery'])
    if actual.get('followup'):
        extra.append('후속 조치 · ' + unique([actual['followup'], actual.get('owner'), actual.get('due')], ' · '))
    if item.get('completed'):
        extra.append('SR 처리 완료')
    return '\n' + '\n'.join(extra) if extra else ''


def result_comparison_row(row):
    before, after = prose(row, 'before'), prose(row, 'after')
    before.images, after.images = row['images']
    return [before, after]


def result_sections(first, rows):
    signs = []
    second = [line('attachment', '붙임 1.  서비스 배포 결과'), line('heading', '❏ 서비스별 배포 결과')]
    for group in rows:
        service = cell(group, 'service', '시스템 미지정')
        second.append(line('label', '○ ' + service.text, parts=['○ ', *service.parts]))
        signs.append([service, cell(group, 'check'), cell(group, 'reviewer'), ''])
        second.append(table(['작업 전 (없을 경우 생략)', '작업 후'], [50, 50],
                            [result_comparison_row(member) for member in group['members']], style='comparison'))
    first.extend([line('label', '○ (담당자 확인)'),
                  table(['서비스명', '확인 결과', '담당자', '서명'], [33, 31, 19, 17], signs, style='sign'),
                  line('note', '※ 작업 결과 상세는 ‘붙임 1. 서비스 배포 결과’ 참고')])
    return second


def report_rows(doc, report):
    snap, notes = report['snapshot'], report['notes']
    baseline = next((r for r in doc['reports'] if r['kind'] == 'PLAN' and r['edition'] == snap.get('baseline')), None)
    sources = list(service_rows(report, baseline))
    rows = list(system_rows(sources, notes, report['kind'] == 'RESULT'))
    # 공통 서비스명과 수기 입력까지 반영한 뒤 실제 표에 표시할 이름으로 분류한다.
    for row in rows:
        if report['final']:
            scope = row.get('scope', row['item']['sr_id'])
            if row['service']:  # 권한으로 가려진 작업 문서의 서비스 분류도 노출하지 않는다.
                categories = report.get('categories', {})
                previous = unique(categories.get(m['item']['sr_id']) for m in row['members'])
                row['category'] = categories.get(scope, previous or row['category'])
        elif not row['defaults']['category']:
            row['defaults']['category'] = service_category(row['service'])
            row['category'] = row['category'] or row['defaults']['category']
        else:
            # 이전 SR별 편집값 또는 기준 계획에서 직접 지정한 구분.
            row['defaults']['inherited_category'] = row['defaults']['category']
    return sources, rows


def render_report(doc, report, *, inline=False):
    """Render saved data only. Call after removing restricted links from the snapshot."""
    snap, notes = report['snapshot'], report['notes']
    result = report['kind'] == 'RESULT'
    sources, rows = report_rows(doc, report)
    title = f"‘{doc['month'][2:4]}년 {int(doc['month'][5:])}월 {doc['number']}차 " + (
        '정기서비스 배포 결과 보고' if result else '정기 서비스 배포 계획 보고')
    date = notes.get('date') or report['confirmed'][:10]
    byline = unique([date.replace('-', '.') + '.' if date else '', notes.get('writer') or report['author']], ' ')
    subtitle = f'<{byline}>' if byline else ''
    credit = line('byline', subtitle)
    if not report['final']:
        prefix = f"{report['edition']}판 초안  "
        credit = line('byline', prefix + subtitle, parts=[prefix + '<', {'key': 'date'}, ' ', {'key': 'writer'}, '>'])
    first = [line('title', title), credit, line('heading', '❏ 개요'), line('label', '○ (목적)')]
    for purpose in (notes.get('purpose') or PURPOSE[report['kind']]).splitlines():
        if purpose.strip():
            first.append(line('purpose', '- ' + purpose.strip().removeprefix('- ')))
    if result and snap.get('started') and snap.get('ended'):
        when = period(snap['started'], snap['ended'])
    elif not snap['start']:
        when = deployment_date(doc).strftime('%Y. %m. %d.(목) 시간 미정')
    else:
        when = period(snap['start'], snap['end'])
    first.append(line('label', '○ (일시)  ' + when, schedule=True))
    if result:
        services = unique([r['service'] or '시스템 미지정' for r in rows], ', ')
        first.append(line('label', '○ (대상)  ' + services, targets=True))
    else:
        first.append(line('label', '○ (현황)  서비스 배포 대상 목록'))
    first.append(service_table(rows, result, legacy=report['final'] and 'worker_ids' not in report))
    if result:
        second = result_sections(first, rows)
    else:
        second = plan_sections(first, rows, snap, notes if report['final'] else {})
    # 연결 문서의 식별 정보는 백오피스에서만 제공한다.
    state = '확정' if report['final'] else '초안'
    stamp = unique([f"{report['edition']}판 {state}", report['author'], report['confirmed'][:16].replace('T', ' '), report['reason']], ' · ')
    second.append(line('stamp', stamp))
    pages = [first, second]
    if not inline or report['final']:
        for page in pages:
            for block in page:
                for key in ('parts', 'edits', 'targets'):
                    block.pop(key, None)
    if not result:
        pages.append(priority_page())
    systems = []
    if inline and not report['final']:
        systems = [{'scope': r['scope'], 'sr_ids': [m['item']['sr_id'] for m in r['members']],
                    'defaults': r['defaults']} for r in rows]
    return pages, [r['defaults'] for r in sources], systems
