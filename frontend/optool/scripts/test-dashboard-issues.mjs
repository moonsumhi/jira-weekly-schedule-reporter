import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import ts from 'typescript'

const source = await readFile(new URL('../src/utils/dashboardIssues.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } })
const { buildAssignedIssueRows, compareIssueDueDates } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`)

function issue(id, dueDate = null, extra = {}) {
  return { id, dueDate, type: 'TASK', number: 1, title: id, projectKey: 'PM', order: 0,
    parentIssueId: null, parentIssueNumber: null, parentIssueTitle: null,
    effectiveEpicId: null, epicNumber: null, epicTitle: null, ...extra }
}
const keys = rows => rows.map(row => row.key)

test('flat lists prioritize overdue and earliest deadlines, with missing or invalid dates last', () => {
  const issues = [issue('none'), issue('later', '2026-12-01'), issue('blank', ''),
    issue('soon', '2026-11-20'), issue('overdue', '2026-11-01'), issue('invalid', 'bad-date')]
  assert.deepEqual(keys([...issues].sort(compareIssueDueDates).map(item => ({ key: item.id }))),
    ['overdue', 'soon', 'later', 'none', 'blank', 'invalid'])
  assert.equal(compareIssueDueDates(issue('utc', '2026-11-20T00:00:00Z'), issue('seoul', '2026-11-20T09:00:00+09:00')), 0)
})

test('epics and standalone tasks share one deadline order based on all descendants', () => {
  const issues = [
    issue('undated'), issue('epic-later', '2026-12-01', { type: 'EPIC' }),
    issue('standalone', '2026-11-15'), issue('epic-soon', null, { type: 'EPIC' }),
    issue('parent', '2026-12-10', { effectiveEpicId: 'epic-soon' }),
    issue('child', '2026-11-10', { type: 'SUB_TASK', parentIssueId: 'parent', effectiveEpicId: 'epic-soon' }),
    issue('own-deadline', '2026-11-05', { type: 'EPIC' }),
  ]
  const before = structuredClone(issues)
  const rows = buildAssignedIssueRows(issues)
  assert.deepEqual(keys(rows), ['own-deadline', 'epic-soon', 'parent', 'child', 'standalone', 'epic-later', 'undated'])
  assert.deepEqual(rows.slice(1, 4).map(row => row.level), [0, 1, 2])
  assert.deepEqual(issues, before)
})

test('parent blocks inside an epic use their earliest child deadline', () => {
  const rows = buildAssignedIssueRows([
    issue('epic', null, { type: 'EPIC' }),
    issue('parent-later', '2026-11-20', { effectiveEpicId: 'epic' }),
    issue('parent-soon', null, { effectiveEpicId: 'epic' }),
    issue('child-soon', '2026-11-10', { type: 'SUB_TASK', parentIssueId: 'parent-soon', effectiveEpicId: 'epic' }),
  ])
  assert.deepEqual(keys(rows), ['epic', 'parent-soon', 'child-soon', 'parent-later'])
})

test('children sort by deadline, retaining saved order and issue number for ties', () => {
  const child = (id, due, order, number = 1) => issue(id, due, { parentIssueId: 'parent', type: 'SUB_TASK', order, number })
  const rows = buildAssignedIssueRows([
    child('no-date', null, -1), child('later', '2026-11-30', 0), issue('parent'),
    child('tie-second', '2026-11-10', 2), child('tie-first', '2026-11-10', 1, 2),
    child('tie-by-number', '2026-11-10', 1, 1),
  ])
  assert.deepEqual(keys(rows), ['parent', 'tie-by-number', 'tie-first', 'tie-second', 'later', 'no-date'])
})

test('unassigned or filtered-out ancestors remain context rows and do not hide urgent work', () => {
  const children = [
    issue('orphan-later', '2026-11-30', { type: 'SUB_TASK', parentIssueId: 'missing', parentIssueNumber: 20,
      parentIssueTitle: '상위 작업', effectiveEpicId: 'missing-epic', epicNumber: 10, epicTitle: '에픽' }),
    issue('orphan-soon', '2026-11-01', { type: 'SUB_TASK', parentIssueId: 'missing', parentIssueNumber: 20,
      parentIssueTitle: '상위 작업', effectiveEpicId: 'missing-epic', epicNumber: 10, epicTitle: '에픽' }),
  ]
  const rows = buildAssignedIssueRows([issue('standalone', '2026-11-15'), ...children])
  assert.deepEqual(keys(rows), ['epic-missing-epic', 'parent-missing', 'orphan-soon', 'orphan-later', 'standalone'])
  assert.deepEqual(rows.slice(0, 2).map(row => row.kind), ['context', 'context'])
  assert.deepEqual(keys(buildAssignedIssueRows([children[1]])), ['epic-missing-epic', 'parent-missing', 'orphan-soon'])
})

test('empty and entirely undated lists preserve a stable order without losing rows', () => {
  assert.deepEqual(buildAssignedIssueRows([]), [])
  assert.deepEqual(keys(buildAssignedIssueRows([issue('first'), issue('second')])), ['first', 'second'])
})
