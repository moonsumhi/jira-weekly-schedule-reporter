import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import ts from 'typescript'

const source = await readFile(new URL('../src/pages/sr/components/deploymentReportFields.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, { compilerOptions: {
  module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022,
} })
const { reportFields, showReportPrefix, workerChoices, matchWorkers } = await import('data:text/javascript;base64,' + Buffer.from(outputText).toString('base64'))

test('작업자 선택은 계정을 구별하고 이름과 팀만 문서에 표시한다', () => {
  const choices = workerChoices([
    { id: '1', team: ' 운영팀 ', name: ' 김예시 ' },
    { id: '2', team: '구축팀', name: '김예시' },
    { id: '3', team: '', name: '박예시' },
    { id: '4', name: '', email: 'no-name@example.org' },
  ])
  assert.deepEqual(choices.map(w => w.label), ['(운영팀) 김예시', '(구축팀) 김예시', '박예시'])
  assert.deepEqual(matchWorkers(choices, '김예시\n박예시'), ['3'])
  assert.deepEqual(matchWorkers(choices, '(구축팀) 김예시\n(운영팀) 김예시\n박예시'), ['2', '1', '3'])
})

test('계획서 세부사항과 결과서 작업 전후에서 빈칸, 목록, 이미지 앞에는 자동 기호를 생략한다', () => {
  assert.equal(showReportPrefix('· ', '**세부 작업**\n확인'), true)
  for (const text of ['', '  ', '· 점검', ' ·점검', '• 점검', '- 목록', '* 목록', '1. 확인', '![](사진)']) {
    assert.equal(showReportPrefix('· ', text), false, text)
    assert.equal(showReportPrefix('- ', text), false, text)
  }
  assert.equal(showReportPrefix('- ', '(개선) 통계 조회'), true)
  assert.equal(showReportPrefix('- ', '- (개선) 통계 조회'), false)
})

test('배포결과서의 작업 전후 사진은 SR별로 묶고 중복과 열람 불가 문서를 제외한다', () => {
  const report = {
    kind: 'RESULT', notes: {}, defaults: [{}, {}], excludedImages: { before1: ['a'] },
    snapshot: {
      items: [{ srId: '1' }, { srId: '2' }],
      links: [
        { srIds: ['1', '2'], reportData: { beforeImages: ['a'], afterImages: ['b'] } },
        { srIds: ['1'], reportData: { beforeImages: ['a', 'c'] } },
        { srIds: ['1'], unavailable: true, reportData: { afterImages: ['d'] } },
      ],
    },
  }
  const fields = reportFields(report, {}, { after1: ['b'] }).services.flatMap(s => s.fields)
  const get = key => fields.find(f => f.key === key)
  assert.deepEqual(get('before1').linkedImages, ['a', 'c'])
  assert.deepEqual(get('before1').savedExcluded, ['a'])
  assert.deepEqual(get('before2').linkedImages, ['a'])
  assert.deepEqual(get('before2').savedExcluded, [])
  assert.deepEqual(get('after1').linkedImages, ['b'])
  assert.equal(get('after1').imagesChanged, true)
  assert.equal(get('after2').imagesChanged, false)
})

test('계획서의 시스템 공통 정보와 SR별 편집란은 미리보기와 같은 키를 유지한다', () => {
  const report = {
    kind: 'PLAN', notes: {}, snapshot: { items: [
      { srId: '1', srNo: 'SR-1', title: '조회 개선' }, { srId: '2', srNo: 'SR-2', title: '저장 오류' },
    ] },
    defaults: [{ summary: '첫 설명' }, { detail: '둘째 세부사항' }],
    systems: [{ scope: 'portal', srIds: ['2', '1'], defaults: { service: 'CONNECT' } }],
  }
  const [system] = reportFields(report).services
  assert.deepEqual(system.common.map(f => f.key), ['serviceportal', 'categoryportal', 'workersportal', 'slotportal'])
  assert.deepEqual(system.requests.map(r => [r.srNo, r.title]), [['SR-2', '저장 오류'], ['SR-1', '조회 개선']])
  assert.deepEqual(system.requests[0].fields.map(f => f.key), ['summary2', 'detail2'])
  assert.equal(system.requests[0].fields[1].original, '둘째 세부사항')
  assert.equal(system.requests[1].fields[0].original, '첫 설명')
  assert.deepEqual(system.fields, [...system.common, ...system.requests.flatMap(r => r.fields)])
})

test('배포계획서의 구분 기본값은 시스템별 서비스명을 편집하면 붙임의 검색 순서대로 바뀐다', () => {
  const report = {
    kind: 'PLAN', notes: {}, snapshot: { items: [{ srId: '1' }, { srId: '2' }] }, defaults: [{}, {}],
    systems: [{ scope: 'portal', srIds: ['1', '2'], defaults: { service: 'CONNECT', category: '대국민 포털' } }],
    categoryRules: [['분석환경내부패키지', '분석환경 관리'], ['분석환경', '유료 서비스'], ['connect', '대국민 포털']],
  }
  const category = (name) => reportFields(report, { serviceportal: name }).services[0].fields
    .find(f => f.key === 'categoryportal').original
  assert.equal(category('분석환경 내부 패키지 서버'), '분석환경 관리')
  assert.equal(category('분석환경 서비스'), '유료 서비스')
  assert.equal(category('Connection Pool'), '')
  assert.equal(category('미지정'), '')
  assert.equal(category('Connect 메타 포털'), '대국민 포털')
  assert.equal(category('Connect WEB'), '대국민 포털')
  assert.equal(category(''), '대국민 포털')
  assert.deepEqual(report.notes, {})
})

test('결과서 대상 표는 서비스별로 작업자를 모으고 SR별 편집과 설명은 유지한다', () => {
  const report = {
    kind: 'RESULT', notes: {}, snapshot: { items: [
      { srId: '1', srNo: 'SR-1', title: '조회 개선', result: { outcome: 'SUCCESS' } },
      { srId: '2', srNo: 'SR-2', title: '저장 오류', result: { outcome: 'ROLLBACK' } },
    ] },
    defaults: [{ summary: '첫 설명', workers: '(운영팀) 김수현\n박지원' },
      { before: '변경 전', after: '변경 후', reviewer: '검토자', workers: '(구축팀) 김수현\n(운영팀) 김수현' }],
    systems: [{ scope: 'portal', srIds: ['2', '1'], defaults: { service: 'CONNECT', reviewer: '서비스 담당' } }],
    categoryRules: [['connect', '대국민 포털']],
  }
  const fields = reportFields(report)
  assert.deepEqual(fields.overview.map(f => f.key), ['date', 'writer'])
  assert.equal('details' in fields, false)
  const {services} = fields
  assert.equal(services.length, 1)
  const [system] = services
  assert.deepEqual(system.common.map(f => f.key), ['serviceportal', 'categoryportal'])
  assert.equal(system.common[1].original, '대국민 포털')
  const request = system.requests[0]
  assert.deepEqual(request.fields.map(f => f.key), ['summary2','before2','after2'])
  assert.equal(request.fields[1].original, '변경 전')
  assert.equal(request.fields[2].original, '변경 후')
  assert.deepEqual(system.confirmation.map(f => f.key), ['reviewerportal','checkportal'])
  assert.equal(system.confirmation[0].original, '서비스 담당')
  assert.deepEqual(system.requests.map(r => r.worker.key), ['workers2', 'workers1'])
  assert.equal(system.sharedWorkers.key, 'workersportal')
  assert.equal(system.sharedWorkers.original, '(구축팀) 김수현\n(운영팀) 김수현\n박지원')
  assert.equal(reportFields(report, { workers2: '—' }).services[0].sharedWorkers.original, '(운영팀) 김수현\n박지원')
  assert.equal(reportFields(report, { workers2: '박지원\n(운영팀) 김수현', workers1: '박지원' }).services[0].sharedWorkers.original, '박지원\n(운영팀) 김수현')
  assert.equal(request.result.outcome, 'ROLLBACK')
  assert.equal(system.fields.length, 12)
  assert.equal(new Set(system.fields.map(f => f.key)).size, 12)
})
