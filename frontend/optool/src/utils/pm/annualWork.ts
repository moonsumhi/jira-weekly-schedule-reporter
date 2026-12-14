import type { AnnualIssue, AnnualWork } from '../../services/pm/annualWork'
import { daysUntil } from '../time/dday'
import { rulePeriod, ruleSummary } from './recurringRule'

export const stateColors = {
  '미등록': 'grey-5', '반복 규칙 연결': 'blue-4', '예정': 'blue-4', '진행 중': 'orange-6',
  '일부 완료': 'blue-4', '완료': 'green-6', '지연': 'red-6', '일부 비공개': 'grey-5',
}
export type WorkState = keyof typeof stateColors

export function workLabel(value: string) {
  return value === '미등록' ? '일정 미등록' : value
}

export function percent(value: number, goal: number | null) {
  return goal ? Math.round(value / goal * 1000) / 10 + '%' : '—'
}

export function counts(issues: AnnualIssue[], today: number) {
  let done = 0, working = 0, delayed = 0, soon = false
  let upcoming: AnnualIssue | undefined, overdue: AnnualIssue | undefined
  for (const issue of issues) {
    if (issue.status === 'DONE' || issue.status === 'IMPLEMENTED') { done++; continue }
    if (issue.status === 'IN_PROGRESS') working++
    if (!issue.due) continue
    const days = daysUntil(issue.due, today)
    if (days === null) continue
    if (days < 0) {
      delayed++
      if (!overdue?.due || issue.due > overdue.due) overdue = issue
    } else {
      if (days <= 7) soon = true
      if (!upcoming?.due || issue.due < upcoming.due) upcoming = issue
    }
  }
  const total = issues.length
  return { total, done, working, planned: total - done - working, open: total - done, delayed, soon, next: upcoming ?? overdue }
}

export function summarize(work: AnnualWork, today: number) {
  const stats = counts(work.issues, today)
  const rules = work.templates.map(t => {
    const stats = counts(work.issues.filter(i => i.templateId === t.id), today)
    const due = stats.next?.due
    const scheduled = due && (daysUntil(due, today) ?? -1) >= 0 && (!t.nextDate || due <= t.nextDate)
    return {
      ...t, stats,
      schedule: t.rule ? [rulePeriod(t.rule), ruleSummary(t.rule), t.rule.time].join(' ') : '확인 불가',
      nextDate: scheduled ? due : t.nextDate,
      nextIssue: scheduled ? stats.next : undefined,
    }
  })
  const expected = !work.restricted && rules.length && rules.every(t => t.expected !== null)
    ? rules.reduce((n, t) => n + (t.expected ?? 0), 0) : null
  const target = work.restricted ? null : expected ?? work.manualTarget
  const direct = work.issues.some(i => !i.templateId)
  const recurring = !!rules.length || work.issues.some(i => i.templateId)
  const linked = !!stats.total || recurring || work.restricted
  const type = [direct && '일회성', recurring && '반복업무'].filter(Boolean).join(' · ') || (work.restricted ? '비공개' : '미등록')
  let state: WorkState
  if (!linked) state = '미등록'
  else if (stats.delayed) state = '지연'
  else if (work.restricted) state = '일부 비공개'
  else if (!stats.total) state = '반복 규칙 연결'
  else if (!stats.open && (target ? stats.done >= target : !recurring)) state = '완료'
  else if (stats.done) state = '일부 완료'
  else if (stats.working) state = '진행 중'
  else state = '예정'
  const missing = rules.reduce((sum, rule) => sum + rule.missing.length, 0)
  return { ...work, ...stats, rules, expected, target, direct, linked, type, state, missing,
    registered: percent(stats.total, target), progress: percent(stats.done, target) }
}

export type WorkRow = ReturnType<typeof summarize>

// 반복은 생성 엔진의 회차 월, 일회성은 현재 마감일(없으면 시작일)을 따른다.
// 0은 월 미정, null은 연간 전체이다.
function issueMonth(row: WorkRow, issue: AnnualIssue) {
  const date = issue.occurrenceDate || issue.due || issue.start
  if (!date) return row.plannedMonth || 0
  return Number(date.slice(0, 4)) === row.year ? Number(date.slice(5, 7)) : 0
}

export function workMonths(row: WorkRow) {
  const months = new Set(row.issues.map(issue => issueMonth(row, issue)))
  for (const rule of row.templates) {
    if (rule.active) rule.monthlyExpected?.forEach((count, i) => { if (count) months.add(i + 1) })
  }
  if (!months.size && !row.restricted) months.add(row.plannedMonth || 0)
  return months
}

export function monthlyWork(row: WorkRow, month: number, today: number) {
  const issues = row.issues.filter(issue => issueMonth(row, issue) === month)
  // 회차 월을 확인할 수 없어 계획 월이나 월 미정에 표시하는 업무도 규칙 연결은 유지한다.
  const hasDates = row.total > 0 || row.templates.some(rule => rule.active && rule.monthlyExpected?.some(Boolean))
  const templates = row.templates.flatMap(rule => {
    const expected = rule.active ? rule.monthlyExpected?.[month - 1] : null
    const generated = issues.some(issue => issue.templateId === rule.id)
    if (!expected && !generated && hasDates) return []
    const missing = rule.missing.filter(date => Number(date.slice(5, 7)) === month)
    return [{ ...rule, expected: expected || null, missing }]
  })
  // 연간 수동 목표를 임의로 월별로 나누지 않는다.
  return summarize({ ...row, templates, issues, manualTarget: null }, today)
}

export const groups = ['분류별', '담당자별', '월별', '분기별'] as const
export type Group = typeof groups[number]

export function breakdown(rows: WorkRow[], group: Group, year: number, today: number) {
  const byPeriod = group === '월별' || group === '분기별'
  const buckets = new Map<string, { label: string; works: Set<string>; issues: AnnualIssue[] }>()
  function bucket(key: string, label = key) {
    let b = buckets.get(key)
    if (!b) {
      b = { label, works: new Set(), issues: [] }
      buckets.set(key, b)
    }
    return b
  }
  const period = (m: number) => group === '월별' ? m + '월' : Math.ceil(m / 3) + '분기'
  if (byPeriod) for (let m = 1; m <= 12; m++) bucket(period(m))
  for (const row of rows) {
    if (!byPeriod) {
      const b = group === '분류별' ? bucket(row.category) : bucket(row.ownerId, row.owner)
      b.works.add(row.id)
      b.issues.push(...row.issues)
      continue
    }
    for (const issue of row.issues) {
      const date = issue.occurrenceDate || issue.due || issue.start
      const key = !date ? '날짜 미정' : Number(date.slice(0, 4)) !== year ? '다른 연도' : period(Number(date.slice(5, 7)))
      const b = bucket(key)
      b.works.add(row.id)
      b.issues.push(issue)
    }
  }
  return [...buckets.values()].map(b => {
    const s = counts(b.issues, today)
    return { 구분: b.label, 업무: b.works.size, 등록: s.total, 완료: s.done, 미완료: s.open, '진행 중': s.working,
      예정: s.planned, '미완료 중 지연': s.delayed, '등록 대비 완료율': percent(s.done, s.total) }
  })
}
