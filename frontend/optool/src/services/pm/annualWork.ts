import { api } from 'src/boot/axios'
import type { IssueStatus } from './issue'
import type { RecurrenceRule } from './recurringIssue'

export interface AnnualIssue {
  id: string
  key: string
  projectId: string
  title: string
  assignee: string | null
  start: string | null
  due: string | null
  status: IssueStatus
  templateId: string | null
  occurrenceDate: string | null
}

export interface AnnualRule {
  id: string
  name: string
  rule: RecurrenceRule | null
  expected: number | null
  allGenerated?: boolean
  monthlyExpected: number[] | null
  nextDate: string | null
  missing: string[]
  active: boolean
  autoEnabled: boolean
}

export interface WorkFields {
  year: number
  name: string
  category: string
  description: string
  ownerId: string
  active: boolean
  plannedMonths: number[]
}

export interface AnnualWork extends WorkFields {
  id: string
  owner: string
  editable: boolean
  restricted: boolean
  issues: AnnualIssue[]
  templates: AnnualRule[]
}

export type LinkKind = 'issues' | 'templates'
const path = '/pm/annual-work'

export async function listAnnualWork(year: number) {
  const { data } = await api.get<(AnnualWork & { plannedMonth?: number | null })[]>(path, { params: { year } })
  return data.map(work => ({
    ...work, plannedMonths: work.plannedMonths ?? (work.plannedMonth ? [work.plannedMonth] : []),
  }))
}

export async function saveWork(id: string | undefined, fields: WorkFields) {
  const { year, name, category, description, active, ownerId, plannedMonths } = fields
  const data = { year, name, category, description, active, owner_id: ownerId,
    planned_months: [...plannedMonths].sort((a, b) => a - b) }
  const response = id ? await api.put<{ id: string }>(path + '/' + id, data) : await api.post<{ id: string }>(path, data)
  return response.data.id
}

export const deleteWork = (id: string) => api.delete(path + '/' + id)
export async function copyWork(year: number) {
  return (await api.post<{ copied: number; skipped: number }>(path + '/copy', null, { params: { year } })).data
}
export const linkTemplate = (work: string, item: string) => api.put([path, work, 'templates', item].join('/'))
export const unlinkItem = (work: string, kind: LinkKind, item: string) => api.delete([path, work, kind, item].join('/'))
