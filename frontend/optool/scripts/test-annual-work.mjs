import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import ts from 'typescript'

async function moduleUrl(file, replacements = {}) {
  let source = await readFile(new URL('../src/utils/' + file + '.ts', import.meta.url), 'utf8')
  for (const [key, value] of Object.entries(replacements)) source = source.replace(key, value)
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } })
  return 'data:text/javascript;base64,' + Buffer.from(outputText).toString('base64')
}
const dates = await moduleUrl('time/dday')
const { dDayLabel } = await import(dates)
const { summarize, breakdown, workLabel, workMonths, monthlyWork } = await import(await moduleUrl('pm/annualWork', {
  '../time/dday': dates, './recurringRule': await moduleUrl('pm/recurringRule'),
}))
const today = Date.parse('2026-04-01T00:00:00Z')
const work = { id: 'work', ownerId: 'u', owner: '김', category: '운영', manualTarget: 8, issues: [], templates: [] }
const rule = { id: 'a', expected: 24, missing: [], rule: { freq: 'monthly', daysOfMonth: [5, 19], time: '09:00' } }
const done = { status: 'DONE', due: '2026-01-01', templateId: 'a' }
const working = { status: 'IN_PROGRESS', due: '2026-04-02', templateId: 'a' }
const row = (issues, templates = [], extra = {}) => summarize({ ...work, issues, templates, ...extra }, today)

test('schedule setup is suggested only when no schedule or recurrence is linked', () => {
  const unlinked = row([])
  assert.equal(workLabel(unlinked.state), '일정 미등록')
  assert.equal(workLabel(unlinked.type), '일정 미등록')
  assert.equal(workLabel(row([], [rule]).state), '반복 규칙 연결')
  assert.equal(workLabel(row([], [], { restricted: true }).state), '일부 비공개')
  assert.equal(workLabel(row([working]).state), '진행 중')
})

test('no generated issue is different from an unlinked work or a missed deadline', () => {
  assert.equal(row([]).state, '미등록')
  const pending = row([], [rule])
  assert.equal(pending.state, '반복 규칙 연결')
  assert.equal(pending.target, 24)
  assert.equal(pending.delayed, 0)
  assert.equal(row([], [rule, { ...rule, id: 'b', expected: 1 }]).target, 25)
  assert.equal(row([], [{ ...rule, expected: null }]).target, 8)
  assert.equal(row([], [rule], { restricted: true }).target, null)
})
test('registration and completion use separate numerators and the live annual goal', () => {
  const r = row([...Array(7).fill(done), working], [rule])
  assert.deepEqual([r.registered, r.progress, r.done, r.working, r.open], ['33.3%', '29.2%', 7, 1, 1])
  assert.equal(r.state, '일부 완료')
  assert.equal(r.soon, true)
  assert.equal(row(Array(24).fill(done), [rule]).state, '완료')
  assert.equal(row([working], [rule]).state, '진행 중')
  assert.equal(row([{ status: 'TODO', due: null }]).state, '예정')
})
test('completed schedules drop out of D-Day, overdue requires a real open due date', () => {
  const overdue = { status: 'TODO', due: '2026-03-29' }
  const r = row([done, working, overdue], [rule])
  assert.equal(r.state, '지연')
  assert.equal(r.delayed, 1)
  assert.equal(dDayLabel(r.next.due, today), 'D-1')
  assert.equal(dDayLabel(row([done, overdue], [rule]).next.due, today), 'D+3')
  assert.equal(dDayLabel(row([done, working]).next.due, today), 'D-1')
  assert.equal(dDayLabel('2026-04-01', today), 'D-Day')
  assert.equal(row([done]).next, undefined)
  assert.equal(row([done]).state, '일부 완료')
})
test('period counts use due dates, start dates and separate undated events', () => {
  const r = row([done, working, { status: 'TODO', start: '2026-04-20' }, { status: 'TODO' }])
  const q = breakdown([r], '분기별', 2026, today)
  assert.deepEqual(q.map(group => group.등록), [1, 2, 0, 0, 1])
  assert.equal(breakdown([r], '월별', 2026, today)[3].업무, 1)
  assert.equal(breakdown([r], '분류별', 2026, today)[0].미완료, 3)
})

test('planned and undated work remain visible until an actual schedule determines the month', () => {
  const plan = { year: 2026, plannedMonth: 5 }
  assert.deepEqual([...workMonths(row([], [], plan))], [5])
  assert.deepEqual([...workMonths(row([]))], [0])
  assert.deepEqual([...workMonths(row([{ status: 'TODO', due: null }], [], plan))], [5])
  const moved = row([{ status: 'DONE', due: '2026-07-31' }, { status: 'TODO', start: '2026-09-01' }], [], plan)
  assert.deepEqual([...workMonths(moved)], [7, 9])
  assert.equal(monthlyWork(moved, 7, today).state, '완료')
  assert.equal(monthlyWork(moved, 9, today).state, '예정')
  assert.equal(moved.state, '일부 완료')
  assert.equal(row([{ status: 'DONE' }, { status: 'TODO' }], [], { manualTarget: 1 }).state, '일부 완료')
})

test('monthly work uses engine occurrence months and never divides annual goals into monthly targets', () => {
  const template = { ...rule, active: true, monthlyExpected: Array(12).fill(2), missing: ['2026-02-19'] }
  const r = row([{ ...done, occurrenceDate: '2026-03-19', due: '2026-04-01' },
    { ...done, occurrenceDate: '2026-03-05' }, working], [template], { year: 2026 })
  assert.equal(workMonths(r).size, 12)
  const march = monthlyWork(r, 3, today)
  assert.equal(march.target, 2)
  assert.equal(march.state, '완료')
  assert.equal(march.done, 2)
  assert.equal(r.state, '일부 완료')
  assert.equal(monthlyWork(r, 2, today).missing, 1)
  const future = monthlyWork(r, 12, today)
  assert.equal(future.state, '반복 규칙 연결')
  assert.equal(future.missing, 0)
  assert.equal(future.total, 0)
  const once = row([], [{ ...template, monthlyExpected: [0,0,0,0,0,0,0,1,0,0,0,0] }], { year: 2026 })
  assert.deepEqual([...workMonths(once)], [8])
  assert.deepEqual([...workMonths(row([], [], { restricted: true }))], [])
})

test('an unknown recurrence month keeps the rule link under the planned or unspecified month', () => {
  const unknown = { ...rule, active: true, monthlyExpected: null, expected: null, rule: null }
  for (const plannedMonth of [null, 4]) {
    const r = row([], [unknown], { year: 2026, plannedMonth })
    const month = plannedMonth ?? 0
    assert.deepEqual([...workMonths(r)], [month])
    const result = monthlyWork(r, month, today)
    assert.equal(result.state, '반복 규칙 연결')
    assert.equal(result.expected, null)
  }
})
