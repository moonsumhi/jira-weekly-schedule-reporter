import {
  outcomes,
  roundName,
  type DeploymentEvent,
  type Outcome,
} from 'src/services/srDeployments';

export const historyTypes = [
  '회차·일정',
  '배포 대상',
  '작업 문서',
  '배포계획서',
  '배포결과서',
  'SR 처리',
];

function category(action: string) {
  if (action.startsWith('배포계획서')) return '배포계획서';
  if (action.startsWith('배포결과서')) return '배포결과서';
  if (action.startsWith('작업')) return '작업 문서';
  if (/반영|실적|처리 완료|자동 처리|미실시/.test(action)) return 'SR 처리';
  if (/SR|대상|이동|이월|재배포/.test(action)) return '배포 대상';
  return '회차·일정';
}

// The API records KST timestamps. Keep the date on both ends of an overnight window.
const timestamp = /(\d{4}-\d\d-\d\d)T(\d\d:\d\d)(?::\d\d)?(?:\+09:00)?/g;
function schedule(text: string) {
  return text
    .replace(timestamp, '$1 $2')
    .replace(/(\d{4}-\d\d-\d\d) (\d\d:\d\d) ~ \1 (\d\d:\d\d)/g, '$1 $2–$3');
}

function actuals(detail: string) {
  const totals = new Map<string, number>();
  const lines = detail.split(/, (?=SR-[\d-]+ \S+ → [A-Z]+\b)/).map((line) =>
    line
      .replace(
        /^(SR-[\d-]+) (\S+) → ([A-Z]+)(\s+)?/,
        (_, no: string, before: string, after: string) => {
          const from = outcomes[before as Outcome] || before;
          const to = outcomes[after as Outcome] || after;
          totals.set(to, (totals.get(to) || 0) + 1);
          return no + ' · ' + from + ' → ' + to + ' · ';
        },
      )
      .replace(/ · $/, ''),
  );
  const summary = [...totals].map(([label, count]) => label + ' ' + count + '건').join(' · ');
  return { summary: lines.length > 1 && summary ? summary : lines[0] || '', lines };
}

function describe(event: DeploymentEvent) {
  const { action, changes = [] } = event;
  let text = event.detail.trim();
  if (action === '실적 임시 저장') return actuals(text);
  if (action === 'SR 편성' || action.startsWith('작업')) {
    const targets = text.match(/^SR-[\d-]+(?:, SR-[\d-]+)+/)?.[0];
    if (targets) {
      const numbers = targets.split(', ');
      const reason = text.slice(targets.length).trim();
      if (numbers.length > 3)
        return {
          summary: 'SR ' + numbers.length + '건' + (reason ? ' · ' + reason : ''),
          lines: reason ? [...numbers, reason] : numbers,
        };
    }
  }
  if (action === '정기 회차 생성' && /^\d{4}-\d\d-[12]$/.test(text))
    text = roundName(text) + ' 정기 배포';
  if (/^(이동|이월|재배포)/.test(action)) {
    text = text.replace(
      /(→ |← )(\d{4}-\d\d-[12])\b/,
      (_, arrow: string, id: string) => arrow + roundName(id),
    );
  }
  if (/일정|관리 권한|배포 총괄|배포 시작|배포 종료|대상 변경/.test(action)) {
    text = schedule(text).replace(/^(SR-[\d-]+) (\d+번) +→ \2$/, '$1 · 순서 $2 유지');
  }
  if (action === '배포 반영' || action === '배포 및 처리 완료')
    text = schedule(text).replace(/^(SR-[\d-]+) /, '$1 · 배포 일시 ');
  if (action === '결과 반영')
    text = text.replace(/ · ([A-Z]+)$/, (_, code: Outcome) => ' · ' + (outcomes[code] || code));
  if (/^배포(계획|결과)서/.test(action)) text = text.replace(/^(\d+판) +/, '$1 · 개정 사유 ');
  if (changes.length > 1)
    return { summary: text + ' · 변경 내역 ' + changes.length + '건', lines: [text, ...changes] };
  if (changes.length) text += ' · ' + changes[0];
  return { summary: text, lines: [text] };
}

function entry(event: DeploymentEvent, id: number) {
  const type = category(event.action);
  const { summary, lines } = describe(event);
  return { ...event, id, type, day: event.at.slice(0, 10), summary, lines };
}
type Entry = ReturnType<typeof entry>;
export interface HistoryRow {
  latest: Entry;
  action: string;
  summary: string;
  entries: Entry[];
}

function related(latest: Entry, previous: Entry) {
  if (
    latest.day !== previous.day ||
    latest.actorId !== previous.actorId ||
    latest.actor !== previous.actor
  )
    return false;
  const edit = /^배포(계획|결과)서 (저장|자료 갱신)$/;
  if (edit.test(latest.action) && edit.test(previous.action))
    return latest.type === previous.type && latest.detail.trim() === previous.detail.trim();
  if (
    previous.action === '반영 요청' &&
    /^(배포 반영|배포 및 처리 완료|반영 실패)$/.test(latest.action)
  )
    return latest.detail.startsWith(previous.detail.trim() + ' ');
  if (previous.action === '이동 요청' && /^(이월|재배포 편성)$/.test(latest.action))
    return latest.detail === previous.detail;
  return (
    previous.action === '이동 예약' &&
    latest.action === '이동 완료' &&
    latest.detail === previous.detail
  );
}

function row(entries: Entry[], terms: string[]): HistoryRow {
  const latest = entries[0]!;
  if (entries.length > 1 && /^배포(계획|결과)서/.test(latest.action)) {
    const saves = entries.filter((e) => e.action.endsWith('저장')).length;
    const refreshes = entries.length - saves;
    const summary = [
      latest.detail.match(/^\d+판/)?.[0],
      saves && '저장 ' + saves + '회',
      refreshes && '자료 갱신 ' + refreshes + '회',
    ]
      .filter(Boolean)
      .join(' · ');
    return { latest, entries, action: latest.type + ' 편집', summary };
  }
  let summary = latest.summary;
  if (terms.length && latest.lines.length > 1) {
    const matches = latest.lines.filter((line) =>
      terms.some((term) => line.toLowerCase().includes(term)),
    );
    if (matches.length === 1) summary = matches[0]!;
  }
  if (summary.length > 120 || summary.split('\n').length > 3)
    summary = summary.split('\n').slice(0, 3).join(' ').slice(0, 110) + '…';
  return { latest, entries, action: latest.action, summary };
}

// The history array is append-only. Its order disambiguates writes in the same second.
export function historyRows(history: DeploymentEvent[], type = '', query = '') {
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const groups: Entry[][] = [];
  for (let i = history.length - 1; i >= 0; i--) {
    const current = entry(history[i]!, i);
    if (type && type !== current.type) continue;
    if (terms.length) {
      const text = [
        current.actor,
        current.action,
        current.at,
        current.detail,
        current.summary,
        ...current.lines,
      ]
        .join(' ')
        .toLowerCase();
      if (!terms.every((term) => text.includes(term))) continue;
    }
    const last = groups.at(-1);
    const newer = last?.at(-1);
    if (!terms.length && last && newer && newer.id === i + 1 && related(newer, current))
      last.push(current);
    else groups.push([current]);
  }
  return groups.map((entries) => row(entries, terms));
}
