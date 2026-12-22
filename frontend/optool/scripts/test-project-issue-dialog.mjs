import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import { setImmediate as settle } from 'node:timers/promises'
import ts from 'typescript'
import { createApp, effectScope } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

const moduleUrl = code => 'data:text/javascript;base64,' + Buffer.from(code).toString('base64')
const mocks = moduleUrl(`
  export const warnings = []
  export const Notify = { create: message => warnings.push(message) }
  export const issueApi = {}
  export const getIssue = (project, id) => issueApi.load(project, id)
`)
const { issueApi, warnings } = await import(mocks)
const source = await readFile(new URL('../src/composables/useProjectIssueDialog.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
})
const { useProjectIssueDialog } = await import(moduleUrl(outputText
  .replace("'vue'", `'${import.meta.resolve('vue')}'`)
  .replace("'vue-router'", `'${import.meta.resolve('vue-router')}'`)
  .replace("'quasar'", `'${mocks}'`)
  .replace("'src/services/pm/issue'", `'${mocks}'`)))

const backlog = '/pm/projects/p1/backlog'
const parent = { projectId: 'p1', id: 'task' }
const child = { projectId: 'p1', id: 'sub' }

async function setup(t, path, load = async (projectId, id) => ({ projectId, id })) {
  warnings.length = 0
  issueApi.load = load
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/pm/projects/:projectId/:view', component: {} }],
  })
  await router.push(path)
  const app = createApp({}).use(router)
  const scope = effectScope()
  t.after(() => scope.stop())
  const reload = t.mock.fn()
  const dialog = app.runWithContext(() => scope.run(() => useProjectIssueDialog(reload)))
  await settle()
  return { ...dialog, router, reload, url: () => router.currentRoute.value.fullPath }
}

test('opening and drilling down keeps a single Back step and preserves the list filter', async t => {
  const list = backlog + '?tag=SSL'
  const d = await setup(t, list)
  d.openDetail(parent)
  await settle()
  assert.equal(d.url(), list + '&issueId=task')
  assert.equal(d.detailIssue.value, parent)
  d.navigateDetail(child)
  await settle()
  assert.equal(d.url(), list + '&issueId=sub')
  assert.equal(d.detailIssue.value, child)
  d.router.back()
  await settle()
  assert.equal(d.url(), list)
  assert.equal(d.detailIssue.value, null)
  assert.equal(d.reload.mock.callCount(), 1)
  d.router.forward()
  await settle()
  assert.deepEqual(d.detailIssue.value, child)
})

test('a direct board link resolves the issue and cleans up only its own parameters on close', async t => {
  const board = '/pm/projects/p1/board?filter=mine'
  const d = await setup(t, board + '&issueId=sub&commentId=c1')
  assert.deepEqual(d.detailIssue.value, child)
  assert.equal(d.commentId.value, 'c1')
  d.closeDetail()
  await settle()
  assert.equal(d.url(), board)
  assert.equal(d.detailIssue.value, null)
})

test('late link responses cannot replace the currently selected issue', async t => {
  let finish
  const d = await setup(t, backlog + '?issueId=task', () => new Promise(resolve => { finish = resolve }))
  d.openDetail(child)
  await settle()
  finish(parent)
  await settle()
  assert.equal(d.detailIssue.value, child)
  assert.equal(d.url(), backlog + '?issueId=sub')
  assert.equal(warnings.length, 0)
})

test('unavailable issues leave the filtered backlog usable', async t => {
  const list = backlog + '?tag=SSL'
  const d = await setup(t, list + '&issueId=missing', async () => {
    throw Object.assign(new Error('missing'), { response: { status: 404 } })
  })
  assert.equal(d.detailIssue.value, null)
  assert.equal(d.url(), list)
  assert.equal(warnings.length, 1)
  assert.match(warnings[0].message, /이슈를 찾을 수 없/)
})
