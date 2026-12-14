import { breakdown, groups, workLabel, type WorkRow } from './annualWork'
import { STATUS_LABEL } from 'src/services/pm/issue'
import { dDayLabel } from '../time/dday'

export async function exportAnnual(rows: WorkRow[], year: number, today: number) {
  const XLSX = await import('xlsx')
  const book = XLSX.utils.book_new()
  function sheet(name: string, data: object[]) {
    if (!data.length) return
    const ws = XLSX.utils.json_to_sheet(data)
    ws['!cols'] = Object.keys(data[0]!).map(key => ({ wch: /업무명|제목|규칙|반복 일정|설명/.test(key) ? 36 : 18 }))
    ws['!autofilter'] = { ref: ws['!ref']! }
    XLSX.utils.book_append_sheet(book, ws, name)
  }
  const base = (r: WorkRow) => ({ 연도: year, 분류: r.category, 업무명: r.name, '관리 담당자': r.owner, '계획 월': r.plannedMonth ? r.plannedMonth + '월' : '' })
  sheet('연간 업무', rows.map(r => ({
    ...base(r), 사용: r.active ? '사용' : '미사용', 상태: workLabel(r.state), 연결: workLabel(r.type), 조회범위: r.restricted ? '일부 비공개' : '전체',
    '규칙 예상': r.expected, 목표: r.target, 등록: r.total, 완료: r.done, 미완료: r.open, '진행 중': r.working,
    예정: r.planned, '미완료 중 지연': r.delayed, 등록률: r.registered, '목표 대비 완료율': r.progress,
    '다음 마감일': r.next?.due ?? '', 설명: r.description,
  })))
  sheet('반복 규칙', rows.flatMap(r => r.rules.map(t => ({
    ...base(r), 규칙: t.name, '반복 일정': t.schedule, '연간 예상': t.expected, 등록: t.stats.total,
    완료: t.stats.done, 미완료: t.stats.open, '다음 회차': t.nextDate, '지난 회차 미생성': t.missing.join(', '),
  }))))
  sheet('스케줄', rows.flatMap(r => r.issues.map(i => ({
    ...base(r), 이슈: i.key, 제목: i.title, 담당자: i.assignee, 시작일: i.start, 마감일: i.due,
    상태: STATUS_LABEL[i.status], 'D-Day': i.status !== 'DONE' && i.due ? dDayLabel(i.due, today) : '',
  }))))
  for (const g of groups) sheet(g, breakdown(rows, g, year, today))
  sheet('집계 기준', [
    { 항목: '월별·분기별', 기준: '반복업무는 회차일, 일회성은 마감일 또는 시작일 기준' },
    { 항목: '지연', 기준: '마감일이 지난 미완료 스케줄 (한국 날짜)' },
    { 항목: '지난 회차 미생성', 기준: '현재 활성 자동 규칙의 마지막 변경일 이후, 어제까지 생성되지 않은 회차' },
  ])
  XLSX.writeFile(book, `연간_업무_${year}.xlsx`)
}
