import type { RecurringIssueTemplate } from 'src/services/pm/recurringIssue'

export const WEEK_LABEL: Record<number, string> = { 1: '1번째', 2: '2번째', 3: '3번째', 4: '4번째', 5: '5번째', [-1]: '마지막' }
export const WEEKDAY_LABEL = ['월', '화', '수', '목', '금', '토', '일']

export function rulePeriod(rule: { freq: string; month?: number | null }): string {
  return rule.freq === 'yearly' ? `매년 ${rule.month}월` : '매월'
}

export function ruleSummary(rule: RecurringIssueTemplate['rule']): string {
  if (rule.mode === 'weekday') {
    return (rule.weekdays ?? [])
      .map((w) => `${WEEK_LABEL[w.week]} ${WEEKDAY_LABEL[w.weekday]}요일`)
      .join(' · ') || '-'
  }
  return `${(rule.daysOfMonth ?? []).join('·')}일`
}
