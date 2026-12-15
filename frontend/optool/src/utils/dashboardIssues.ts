import type { Issue } from 'src/services/pm/issue'

type AssignedIssueRow = {
  kind: 'issue'
  key: string
  issue: Issue
  level: 0 | 1 | 2
}

type HierarchyContextRow = {
  kind: 'context'
  key: string
  projectKey: string
  number: number
  title: string
  level: 0 | 1
}

export type DashboardIssueRow = AssignedIssueRow | HierarchyContextRow

type IssueBlock = {
  epicId: string | null
  epicNumber: number | null
  epicTitle: string | null
  projectKey: string
  rows: DashboardIssueRow[]
}

function dueTime(issue: Pick<Issue, 'dueDate'>): number {
  const value = issue.dueDate ? Date.parse(issue.dueDate) : NaN
  return Number.isFinite(value) ? value : Infinity
}

function compareTimes(left: number, right: number): number {
  return left === right ? 0 : left < right ? -1 : 1
}

export function compareIssueDueDates(left: Pick<Issue, 'dueDate'>, right: Pick<Issue, 'dueDate'>): number {
  return compareTimes(dueTime(left), dueTime(right))
}

function earliestDue(rows: readonly DashboardIssueRow[]): number {
  return rows.reduce((earliest, row) => row.kind === 'issue'
    ? Math.min(earliest, dueTime(row.issue)) : earliest, Infinity)
}

/** Keep parents and children together; prioritize each block's earliest deadline. */
export function buildAssignedIssueRows(issues: readonly Issue[]): DashboardIssueRow[] {
  const epics = issues.filter(issue => issue.type === 'EPIC')
  const epicById = new Map(epics.map(issue => [issue.id, issue]))
  const mainIssues = issues.filter(issue => issue.type !== 'EPIC' && !issue.parentIssueId)
  const childrenByParent = new Map<string, Issue[]>()

  for (const issue of issues) {
    if (issue.parentIssueId) {
      const children = childrenByParent.get(issue.parentIssueId) ?? []
      children.push(issue)
      childrenByParent.set(issue.parentIssueId, children)
    }
  }
  for (const children of childrenByParent.values()) {
    children.sort((a, b) => compareIssueDueDates(a, b) || a.order - b.order || a.number - b.number)
  }

  const blocks: IssueBlock[] = []
  for (const issue of mainIssues) {
    const children = childrenByParent.get(issue.id) ?? []
    const mainLevel = issue.effectiveEpicId ? 1 : 0
    const rows: DashboardIssueRow[] = [
      { kind: 'issue', key: issue.id, issue, level: mainLevel },
    ]
    for (const child of children) {
      rows.push({ kind: 'issue', key: child.id, issue: child, level: mainLevel === 1 ? 2 : 1 })
    }
    blocks.push({
      epicId: issue.effectiveEpicId,
      epicNumber: issue.epicNumber,
      epicTitle: issue.epicTitle,
      projectKey: issue.projectKey ?? '',
      rows,
    })
    childrenByParent.delete(issue.id)
  }

  for (const [parentId, children] of childrenByParent) {
    const firstChild = children[0]!
    const parentLevel = firstChild.effectiveEpicId ? 1 : 0
    const rows: DashboardIssueRow[] = []
    if (firstChild.parentIssueNumber && firstChild.parentIssueTitle) {
      rows.push({
        kind: 'context',
        key: `parent-${parentId}`,
        projectKey: firstChild.projectKey ?? '',
        number: firstChild.parentIssueNumber,
        title: firstChild.parentIssueTitle,
        level: parentLevel,
      })
    }
    for (const child of children) {
      rows.push({ kind: 'issue', key: child.id, issue: child, level: parentLevel === 1 ? 2 : 1 })
    }
    blocks.push({
      epicId: firstChild.effectiveEpicId,
      epicNumber: firstChild.epicNumber,
      epicTitle: firstChild.epicTitle,
      projectKey: firstChild.projectKey ?? '',
      rows,
    })
  }

  blocks.sort((a, b) => compareTimes(earliestDue(a.rows), earliestDue(b.rows)))
  const groups: DashboardIssueRow[][] = []
  for (const epic of epics) {
    groups.push([
      { kind: 'issue', key: epic.id, issue: epic, level: 0 },
      ...blocks.filter(block => block.epicId === epic.id).flatMap(block => block.rows),
    ])
  }

  const remainingBlocks = blocks.filter(block => !block.epicId || !epicById.has(block.epicId))
  const renderedEpicIds = new Set<string>()
  for (const block of remainingBlocks) {
    if (!block.epicId) {
      groups.push(block.rows)
      continue
    }
    if (renderedEpicIds.has(block.epicId)) continue

    const rows: DashboardIssueRow[] = []
    if (block.epicNumber && block.epicTitle) {
      rows.push({
        kind: 'context',
        key: `epic-${block.epicId}`,
        projectKey: block.projectKey,
        number: block.epicNumber,
        title: block.epicTitle,
        level: 0,
      })
    }
    rows.push(...remainingBlocks.filter(item => item.epicId === block.epicId).flatMap(item => item.rows))
    groups.push(rows)
    renderedEpicIds.add(block.epicId)
  }

  return groups.sort((a, b) => compareTimes(earliestDue(a), earliestDue(b))).flat()
}
