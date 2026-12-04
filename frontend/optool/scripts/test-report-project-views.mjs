import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import ts from 'typescript'

const source = await readFile(new URL('../src/utils/reportProjectViews.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } })
const { getReportProjectViews, parseReportProjectView } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`)

function project(projectId, items = {}) {
  return { projectId, completed: [], inProgress: [], delayed: [], upcoming: [], ...items }
}

test('include my completed, current, delayed and upcoming work, once per project', () => {
  const mine = { assigneeId: '7' }, teammate = { assigneeId: '8' }
  const projects = [
    project('complete', { completed: [mine] }),
    project('current', { inProgress: [mine, teammate], delayed: [mine] }),
    project('delayed', { delayed: [mine] }),
    project('upcoming', { upcoming: [mine] }),
    project('teammate', { completed: [teammate], upcoming: [teammate] }),
    project('unassigned', { inProgress: [{ assigneeId: null }] }),
  ]
  const before = structuredClone(projects)
  const views = getReportProjectViews(projects, 7, [])
  assert.deepEqual(views.mine.map(p => p.projectId), ['complete', 'current', 'delayed', 'upcoming'])
  assert.equal(views.mine[1], projects[1], 'retain the entire original project including teammates')
  assert.deepEqual(views.mine[1].inProgress, [mine, teammate])
  assert.equal(views.all, projects)
  assert.deepEqual(projects, before, 'leave report data used by other views and exports unchanged')
})

test('favorites only include projects in this report, retaining report order without duplicates', () => {
  const projects = [project('a'), project('b'), project('c')]
  const views = getReportProjectViews(projects, '7', ['c', 'outside-report', 'a', 'a'])
  assert.deepEqual(views.favorites, [projects[0], projects[2]])
  assert.deepEqual(views.mine, [])
})

test('unknown users never match unassigned work, while numeric zero is a valid account', () => {
  const projects = [project('unassigned', { completed: [{ assigneeId: null }] }), project('zero', { upcoming: [{ assigneeId: '0' }] })]
  for (const userId of [null, undefined]) assert.deepEqual(getReportProjectViews(projects, userId, []).mine, [])
  assert.deepEqual(getReportProjectViews(projects, 0, []).mine, [projects[1]])
  assert.deepEqual(getReportProjectViews([], '7', ['missing']), { all: [], mine: [], favorites: [] })
})

test('restore only supported view preferences', () => {
  for (const view of ['all', 'mine', 'favorites']) assert.equal(parseReportProjectView(view), view)
  for (const value of [null, '', 'invalid', '{"view":"mine"}']) assert.equal(parseReportProjectView(value), 'all')
})
