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
const { summarize, breakdown, workLabel, matchesPlannedMonth, formatPlannedMonths } = await import(await moduleUrl('pm/annualWork', {
  '../time/dday': dates, './recurringRule': await moduleUrl('pm/recurringRule'),
}))
const today = Date.parse('2026-04-01T00:00:00Z')
const work = { id: 'work', ownerId: 'u', owner: '김', category: '운영', manualTarget: 8, issues: [], templates: [] }
const rule = { id: 'a', active: true, expected: 24, missing: [], rule: { freq: 'monthly', daysOfMonth: [5, 19], time: '09:00' } }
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
  assert.equal(pending.delayed, 0)
})

test('one-off completion uses the linked schedules even when a legacy goal exists', () => {
  const oneOff = { status: 'DONE' }
  const finished = row([oneOff], [], { manualTarget: 8 })
  assert.equal(finished.state, '완료')
  assert.equal(row([oneOff, { status: 'IMPLEMENTED' }]).state, '완료')
  assert.equal(row([oneOff, { status: 'TODO' }], [], { manualTarget: 1 }).state, '일부 완료')
  assert.equal(row([oneOff], [], { restricted: true }).state, '일부 비공개')
  assert.equal(row([], [], { manualTarget: 1 }).state, '미등록')
})

test('a one-off or a different rule cannot substitute for remaining occurrences', () => {
  const a = { ...rule, expected: 1 }
  const b = { ...a, id: 'b' }
  const direct = { status: 'DONE' }
  assert.equal(row([done, direct], [a, b]).state, '일부 완료')
  assert.equal(row([done, done], [a, b]).state, '일부 완료')
  assert.equal(row([done, { ...done, templateId: 'b' }], [a, b]).state, '완료')
  assert.equal(row([done], [{ ...a, nextDate: '2026-12-05' }]).state, '일부 완료')
  assert.equal(row([done], [{ ...a, missing: ['2026-03-05'] }]).state, '일부 완료')
  assert.equal(row([done], [{ ...a, expected: null }]).state, '일부 완료')
  assert.equal(row([done], [{ ...rule, active: false }]).state, '완료')
})

test('an October rule is complete after its three schedules, even with a full-year preview of twelve', () => {
  const monthly = { ...rule, expected: 12, allGenerated: true }
  const issues = ['2026-10-22', '2026-11-26', '2026-12-24'].map(occurrenceDate => ({ ...done, occurrenceDate }))
  assert.equal(row(issues, [monthly], { manualTarget: 12 }).state, '완료')
  assert.equal(row(issues, [{ ...monthly, allGenerated: false }]).state, '일부 완료')
  assert.equal(row([done, done, working], [monthly]).state, '일부 완료')
  assert.equal(row([...issues, { status: 'TODO' }], [monthly]).state, '일부 완료')
  assert.equal(row(issues, [monthly, { ...rule, id: 'b', allGenerated: false }]).state, '일부 완료')
  assert.equal(row([], [monthly]).state, '반복 규칙 연결')
})

test('recurring work waits for all occurrences and all open schedules', () => {
  const r = row([...Array(7).fill(done), working], [rule])
  assert.deepEqual([r.done, r.working, r.open], [7, 1, 1])
  assert.equal(row([done], [rule]).state, '일부 완료')
  assert.equal(r.state, '일부 완료')
  assert.equal(r.next, working)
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
  assert.equal(row([done], [rule]).state, '일부 완료')
})
test('period counts use due dates, start dates and separate undated events', () => {
  const r = row([done, working, { status: 'TODO', start: '2026-04-20' }, { status: 'TODO' }])
  const q = breakdown([r], '분기별', 2026, today)
  assert.deepEqual(q.map(group => group.등록), [1, 2, 0, 0, 1])
  assert.equal(breakdown([r], '월별', 2026, today)[3].업무, 1)
  assert.equal(breakdown([r], '분류별', 2026, today)[0].미완료, 3)
})

const visibleMonths = work => Array.from({ length: 13 }, (_, m) => m).filter(m => matchesPlannedMonth(work, m))

test('a January plan stays in January even with a December schedule, D-Day and progress use real schedules', () => {
  const schedule = { status: 'BACKLOG', start: '2026-12-01', due: '2026-12-10' }
  const plan = { year: 2026, plannedMonths: [1] }
  const r = row([schedule], [], plan)
  assert.deepEqual(visibleMonths(r), [1])
  assert.equal(matchesPlannedMonth(r, null), true)
  assert.equal(r.total, 1)
  assert.equal(r.next.due, '2026-12-10')
  const changed = row([{ ...schedule, due: '2026-02-10' }], [], plan)
  assert.deepEqual(visibleMonths(changed), [1])
  assert.equal(changed.state, '지연')
})

test('plans with no schedule, one-off schedules and recurring schedules match only selected months', () => {
  const plannedMonths = [1, 4, 7, 10]
  const plan = { year: 2026, plannedMonths }
  const template = { ...rule, active: true, monthlyExpected: Array(12).fill(2), missing: ['2026-02-19'] }
  const recurring = row([{ ...done, occurrenceDate: '2026-03-05' }, working], [template], plan)
  const records = [row([], [], plan), row([{ status: 'TODO', due: '2026-11-01' }], [], plan), recurring]
  for (const r of records) assert.deepEqual(visibleMonths(r), plannedMonths)
  assert.equal(records.filter(r => matchesPlannedMonth(r, null)).length, 3)
  assert.deepEqual([recurring.total, recurring.done, recurring.missing], [2, 1, 1])
  assert.equal(recurring.state, '일부 완료')
  assert.deepEqual(visibleMonths({ ...recurring, plannedMonths: [2] }), [2])
})

test('unplanned work remains in the unspecified group regardless of dates and rules', () => {
  const plan = { year: 2026, plannedMonths: [] }
  const pending = row([], [{ ...rule, active: true, monthlyExpected: Array(12).fill(2) }], plan)
  for (const r of [row([], [], plan), pending, row([working], [], plan)]) {
    assert.deepEqual(visibleMonths(r), [0])
    assert.equal(matchesPlannedMonth(r, null), true)
  }
  assert.equal(pending.state, '반복 규칙 연결')
  assert.equal(pending.total, 0)
  const privateWork = row([], [], { ...plan, plannedMonths: [1, 5], restricted: true })
  assert.deepEqual(visibleMonths(privateWork), [1, 5])
  assert.equal(privateWork.state, '일부 비공개')
})

test('plan labels cover unselected, single, multiple and all months', () => {
  assert.equal(formatPlannedMonths([]), '미정')
  assert.equal(formatPlannedMonths([1]), '1월')
  assert.equal(formatPlannedMonths([1, 4, 7, 10]), '1·4·7·10월')
  const months = Array.from({ length: 12 }, (_, i) => i + 1)
  assert.equal(formatPlannedMonths(months), '매월')
  assert.deepEqual(visibleMonths({ plannedMonths: months }), months)
})
