const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const { test } = require('node:test')
const ts = require('typescript')

function loadService(relativePath) {
  const requests = []
  const api = { get: async (...args) => { requests.push(args); return { data: [] } } }
  const source = fs.readFileSync(path.join(__dirname, '..', relativePath), 'utf8')
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const exports = {}
  vm.runInNewContext(compiled, {
    exports,
    require: (name) => {
      assert.ok(['src/boot/axios', 'boot/axios'].includes(name))
      return { api }
    },
  })
  return { exports, requests }
}

for (const [file, method, args, url] of [
  ['project', 'listProjectCatalog', [], '/pm/projects'],
  ['reports', 'getWeeklyReport', ['report-1'], '/pm/weekly-reports/report-1'],
  ['reports', 'getMonthlyReport', ['report-1'], '/pm/monthly-reports/report-1'],
]) {
  test(`${method}: background refresh must not extend the session; manual read stays active`, async () => {
    const { exports, requests } = loadService(`src/services/pm/${file}.ts`)
    await exports[method](...args)
    await exports[method](...args, true)
    assert.equal(requests[0][0], url)
    assert.equal(requests[0][1].headers['X-Background-Poll'], undefined)
    assert.equal(requests[1][0], url)
    assert.equal(requests[1][1].headers['X-Background-Poll'], '1')
  })
}
