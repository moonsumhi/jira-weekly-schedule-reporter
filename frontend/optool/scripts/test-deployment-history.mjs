import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import ts from 'typescript'

async function moduleUrl(file, imports = {}) {
  let source = await readFile(new URL(file, import.meta.url), 'utf8')
  for (const [specifier, url] of Object.entries(imports)) source = source.replace(`'${specifier}'`, `'${url}'`)
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  })
  return `data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`
}
const service = await moduleUrl('../src/services/srDeployments.ts', {
  'src/boot/axios': 'data:text/javascript,export const api = {}',
})
const { historyRows } = await import(await moduleUrl('../src/pages/sr/components/deploymentHistory.ts', {
  'src/services/srDeployments': service,
}))

const event = (action, detail, overrides = {}) => ({
  at: '2026-12-23T20:05:42+09:00', actor: '김민지', actorId: 'A', action, detail, ...overrides,
})

test('같은 작성자·날짜·판의 연속 편집만 묶고 원래 순서와 변경 항목을 보존한다', () => {
  const history = [
    event('배포계획서 저장', '1판', { at: '2026-12-22T21:12:00+09:00' }),
    event('배포계획서 저장', '1판', { actorId: 'B' }),
    event('배포계획서 저장', '1판 ', { changes: ['SR-2026-0021 · 설명'] }),
    event('배포계획서 자료 갱신', '1판'),
    event('배포계획서 저장', '2판 수정'),
    event('배포계획서 확정', '2판 수정'),
    event('배포결과서 저장', '2판 수정'),
  ]
  const saved = structuredClone(history)
  const rows = historyRows(history)
  assert.deepEqual(rows.map(r => r.entries.length), [1, 1, 1, 2, 1, 1])
  assert.equal(rows[3].entries[0].action, '배포계획서 자료 갱신')
  assert.match(rows[3].summary, /1판.*저장 1회.*자료 갱신 1회/)
  assert.deepEqual(history, saved)
  assert.equal(historyRows(history, '배포계획서', '김민지 sr-2026-0021 설명').length, 1)
  assert.equal(historyRows(history, '배포결과서', '0021').length, 0)
})

test('같은 SR의 연속 요청과 반영 결과만 묶고 실패 사유와 별도 재시도를 유지한다', () => {
  const history = [
    event('반영 요청', 'SR-1'), event('반영 요청', 'SR-2'),
    event('반영 실패', 'SR-2 PM · 다시 확인하세요.'),
    event('반영 요청', 'SR-2'), event('배포 반영', 'SR-2 2026-12-23T19:05:00+09:00'),
  ]
  const rows = historyRows(history)
  assert.deepEqual(rows.map(r => r.entries.length), [2, 2, 1])
  assert.match(rows[0].summary, /SR-2.*19:05/)
  assert.doesNotMatch(rows[0].summary, /T19|\+09/)
  assert.match(rows[1].summary, /PM · 다시 확인하세요/)
  assert.equal(historyRows(history, '', '반영 요청').length, 3)
})

test('이전 기록의 일정, 이월 회차와 실적 코드를 읽기 쉽게 표시하고 사용자가 쓴 사유는 보존한다', () => {
  const history = [
    event('일정 변경', '일정 미정 → 2026-12-23T17:00:00+09:00 ~ 2026-12-23T17:40:00+09:00'),
    event('이월', 'SR-3 → 2027-01-1 검토 보류'),
    event('실적 임시 저장', 'SR-2 미입력 → SUCCESS 확인, 재점검, SR-3 SUCCESS → ROLLBACK 오류'),
    event('결과 반영', 'SR-3 · FAILED'),
    event('회차 취소', '접수 번호 2026-11-1, SUCCESS 문구 수정'),
  ]
  const rows = historyRows(history)
  assert.equal(rows[0].summary, history.at(-1).detail)
  assert.equal(rows[1].summary, 'SR-3 · 실패')
  assert.match(rows[2].summary, /성공 1건.*원복 1건/)
  assert.deepEqual(rows[2].entries[0].lines, ['SR-2 · 미입력 → 성공 · 확인, 재점검', 'SR-3 · 성공 → 원복 · 오류'])
  assert.equal(historyRows(history, 'SR 처리', 'SR-2')[0].summary, 'SR-2 · 미입력 → 성공 · 확인, 재점검')
  assert.equal(rows[3].summary, 'SR-3 → 2027년 1월 1차 검토 보류')
  assert.match(rows[4].summary, /^일정 미정 → .*12.*23.*17:00.*17:40$/)
  assert.doesNotMatch(rows[4].summary, /T17|\+09/)
  assert.deepEqual(historyRows([]), [])
})

test('여러 SR의 편성 내역과 긴 사유는 접어 두고 전체 원문을 유지한다', () => {
  const numbers = ['SR-1', 'SR-2', 'SR-3', 'SR-4', 'SR-5'].join(', ')
  const reason = '확인 후 배포 '.repeat(100).trim()
  const history = [event('SR 편성', numbers), event('회차 취소', reason)]
  const [cancel, add] = historyRows(history)
  assert.ok(cancel.summary.length < 150)
  assert.deepEqual(cancel.latest.lines, [reason])
  assert.match(add.summary, /5건/)
  assert.match(add.latest.lines.join(', '), /SR-5/)
  assert.match(historyRows(history, '배포 대상', 'sr-4')[0].summary, /SR-4/)
})
