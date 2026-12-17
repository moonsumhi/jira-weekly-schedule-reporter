import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import ts from 'typescript'

const moduleUrl = code => 'data:text/javascript;base64,' + Buffer.from(code).toString('base64')
const inspection = moduleUrl(`
  export async function searchInspectionAssets(search, ids) {
    if (!ids.length) throw new Error('Unexpected asset lookup')
    return ids.filter(id => id !== 'deleted').map(id => ({ id }))
  }
  export const getInspectionTasks = undefined, registerInspection = undefined, changeInspection = undefined
`)
const source = await readFile(new URL('../src/services/pm/issueInspection.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
})
const { inspectionTargets } = await import(moduleUrl(outputText.replace('../inspection', inspection)))

test('empty asset selection automatically creates a common inspection target', async () => {
  assert.deepEqual(await inspectionTargets([]), { asset_ids: [], common: true })
})

test('adding and removing assets recalculates the inspection target', async () => {
  const ids = ['server', 'network']
  assert.deepEqual(await inspectionTargets(ids), { asset_ids: ['server', 'network'], common: false })
  ids.pop()
  assert.deepEqual(await inspectionTargets(ids), { asset_ids: ['server'], common: false })
  ids.pop()
  assert.deepEqual(await inspectionTargets(ids), { asset_ids: [], common: true })
})

test('an unavailable asset cannot silently turn a targeted inspection into a common one', async () => {
  await assert.rejects(inspectionTargets(['deleted']), /삭제된 항목/)
})
