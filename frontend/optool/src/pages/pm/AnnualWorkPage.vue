<template>
  <q-page class="bo-page q-pa-md annual-page">
    <div class="bo-page-heading">
      <h1 class="bo-page-title">연간 업무관리</h1>
      <div class="period-picker" role="group" aria-label="조회 기간">
        <q-btn flat dense round icon="chevron_left" aria-label="이전 연도" :disable="year <= 1901" @click="year--" />
        <q-select v-model="year" dense borderless :options="years" :display-value="year + '년'" aria-label="조회 연도" />
        <q-btn flat dense round icon="chevron_right" aria-label="다음 연도" :disable="year >= 9998" @click="year++" />
        <q-separator vertical inset />
        <q-btn flat dense no-caps class="month-trigger" :aria-label="'조회 월 선택, ' + monthLabel">
          {{ monthLabel }}<q-icon name="arrow_drop_down" />
          <q-menu role="dialog" aria-label="조회 월 선택" anchor="bottom right" self="top right" :offset="[0, 8]">
            <div class="month-options">
              <button v-for="option in periods" :key="option.label" v-close-popup type="button"
                :aria-pressed="month === option.month" :data-autofocus="month === option.month || undefined"
                :aria-current="option.month && option.month === currentMonth ? 'date' : undefined"
                @click="month = option.month">{{ option.label }}</button>
            </div>
          </q-menu>
        </q-btn>
      </div>
      <q-space />
      <div v-if="data.length && !error" class="bo-page-actions">
        <q-btn flat icon="content_copy" label="전년도 복사" :loading="copying" @click="copy" />
        <q-btn unelevated color="primary" icon="add" label="업무 등록" @click="view = 'new'" />
      </div>
    </div>
    <q-banner v-if="error" rounded class="text-negative" inline-actions>
      {{ error }} <template #action><q-btn flat label="다시 시도" @click="reload" /></template>
    </q-banner>
    <q-card v-else-if="!rows.length" flat bordered class="empty start" :aria-busy="loading">
      <q-spinner v-if="loading" color="primary" size="28px" aria-label="업무 불러오는 중" />
      <template v-else-if="!data.length">
        <q-icon name="event_note" size="36px" />
        <h2>{{ year }}년에 할 업무를 등록하세요</h2>
        <p>일정이 정해지지 않아도 업무를 등록할 수 있습니다.<br />필요할 때 스케줄을 추가하거나 반복업무를 연결하세요.</p>
        <div class="start-actions">
          <q-btn unelevated color="primary" icon="add" label="업무 등록" @click="view = 'new'" />
          <q-btn flat icon="content_copy" label="전년도 복사" :loading="copying" @click="copy" />
        </div>
      </template>
      <template v-else>
        <q-icon name="event_note" size="32px" />
        <h2>{{ periodLabel }} 업무가 없습니다</h2>
        <q-btn flat color="primary" label="연간 전체 보기" @click="month = null" />
      </template>
    </q-card>
    <template v-else>
      <q-card flat bordered class="summary q-mb-md" :aria-busy="loading">
        <div class="summary-options" role="group" aria-label="업무 현황별 조회">
          <button v-for="item in scopes" :key="item.label" type="button" :aria-pressed="scope === item.label"
            :class="{ 'has-delay': item.label === '지연' && late }" @click="selectScope(item.label)">
            <span><q-icon :name="item.icon" size="17px" />{{ workLabel(item.label) }}</span>
            <strong>{{ item.count }}</strong>
          </button>
        </div>
        <div v-if="summary.total" class="schedules">
          <div class="schedule-title">
            <span>등록 스케줄 <b>{{ summary.total }}건</b></span>
            <span>스케줄 완료율 <b>{{ percent(summary.done, summary.total) }}</b></span>
          </div>
          <q-linear-progress :value="summary.done / summary.total" rounded size="6px" />
          <div class="schedule-counts">
            <span>예정 <b>{{ summary.planned }}</b></span>
            <span>진행 중 <b>{{ summary.working }}</b></span>
            <span>완료 <b>{{ summary.done }}</b></span>
          </div>
        </div>
        <div v-else-if="needsSchedule" class="schedules hint">
          <strong>일정을 정할 업무를 선택하세요</strong>
          <span>상세 보기에서 스케줄을 추가하거나 반복업무를 연결할 수 있습니다.</span>
        </div>
        <div v-else-if="linked && !rows.some(r => r.restricted)" class="schedules hint">
          <strong>반복업무가 연결되어 있습니다</strong>
          <span>스케줄이 생성되면 여기에 진행 상황이 표시됩니다.</span>
        </div>
        <div v-else class="schedules hint">조회할 수 있는 스케줄이 없습니다.</div>
      </q-card>
      <p v-if="rows.some(r => r.restricted)" class="muted">프로젝트 접근 권한이 있는 스케줄만 집계됩니다.</p>
      <q-card flat bordered class="workspace">
        <div class="list-header">
          <h2>{{ periodLabel }} 업무 <span>{{ filtered.length }}건</span></h2>
          <span v-if="summary.total && needsSchedule" class="list-hint">상세 보기에서 스케줄을 추가하거나 반복업무를 연결하세요.</span>
          <q-space />
          <q-btn flat dense round icon="refresh" aria-label="새로고침" :loading="loading" @click="reload">
            <q-tooltip>새로고침</q-tooltip>
          </q-btn>
          <q-btn flat dense icon="file_download" label="엑셀" :disable="!filtered.length || loading"
            :loading="exporting" @click="download"><q-tooltip>선택한 업무의 연간 내역 다운로드</q-tooltip></q-btn>
        </div>
        <div role="search" aria-label="연간 업무 검색" class="filters" :class="{ expanded }">
          <q-input v-model="query" class="search" dense outlined clearable placeholder="업무명 검색" aria-label="업무명 검색">
            <template #prepend><q-icon name="search" size="20px" /></template>
          </q-input>
          <q-select v-model="category" :options="categories" dense outlined clearable label="업무 분류" />
          <q-select v-model="owner" :options="owners" dense outlined clearable emit-value map-options label="관리 담당자" />
          <q-select v-model="state" :options="Object.keys(stateColors)" :option-label="workLabel" dense outlined clearable label="진행 상태" />
          <q-btn class="filter-toggle" outline icon="tune" :aria-expanded="expanded" :class="{ 'text-primary': expanded }"
            :icon-right="expanded ? 'expand_less' : 'expand_more'" @click="expanded = !expanded">
            필터{{ filterCount ? ' ' + filterCount : '' }}
          </q-btn>
          <q-btn v-if="hasFilters" flat round dense icon="restart_alt" aria-label="초기화" @click="reset">
            <q-tooltip>검색 조건 초기화</q-tooltip>
          </q-btn>
          <div v-if="expanded" class="more-filters">
            <q-select v-model="type" :options="['일회성', '반복업무', '미등록', '스케줄 0건', '지난 회차 미생성']" :option-label="workLabel" dense outlined clearable label="연결 유형" />
            <q-select v-model="deadline" :options="['7일 이내', '지연']" dense outlined clearable label="D-Day" />
            <q-select v-model="usage" :options="['사용', '미사용']" dense outlined clearable label="사용 여부" />
          </div>
          <div v-else-if="filterCount" class="applied">
            <q-chip v-for="f in activeFilters" :key="f.label" dense removable :class="{ 'compact-only': f.main }"
              @remove="f.clear()">{{ f.label }} · {{ f.value }}</q-chip>
          </div>
        </div>
        <div v-if="!loading && !filtered.length" class="empty">
          <q-icon name="search_off" size="32px" />
          <strong>조건에 맞는 업무가 없습니다.</strong>
          <q-btn flat color="primary" label="검색 조건 초기화" @click="reset" />
        </div>
        <q-table v-else flat class="works" :class="{ unlinked: !linked }" :rows="filtered" :columns="columns" row-key="id"
          :visible-columns="visibleColumns" :loading="loading" v-model:pagination="pagination" :hide-pagination="filtered.length <= 10"
          :rows-per-page-options="[10, 20, 50]" rows-per-page-label="페이지당 업무" @row-click="(_, row) => selected = row.id">
          <template #body-cell-name="p">
            <q-td :props="p" class="work-name">
              <span :id="'annual-title-' + p.row.id" class="work-title">{{ p.row.name }}</span>
              <div v-if="p.row.description || (month === null && !p.row.linked)" class="muted ellipsis">
                <span v-if="month === null && !p.row.linked" class="plan">{{ p.row.plannedMonth ? p.row.plannedMonth + '월 계획' : '월 미정' }}</span>
                <span class="work-description">{{ p.row.description }}</span>
              </div>
            </q-td>
          </template>
          <template #body-cell-category="p">
            <q-td :props="p" class="category">{{ p.row.category }}</q-td>
          </template>
          <template #body-cell-owner="p">
            <q-td :props="p" class="owner">{{ p.row.owner }}</q-td>
          </template>
          <template #body-cell-progress="p">
            <q-td :props="p" class="goal">
              <span class="mobile-label">연간 완료 / 목표</span>
              <div class="goal-label">
                <span v-if="p.row.annual.restricted">일부 비공개</span>
                <span v-else-if="p.row.annual.target"><b>{{ p.row.annual.done }}</b> / {{ p.row.annual.target }}회</span>
                <span v-else>{{ p.row.annual.done }}건 완료</span>
                <q-icon v-if="p.row.annual.state === '완료'" name="check_circle" class="fulfilled" size="17px" aria-label="연간 이행 완료" />
                <b v-else-if="p.row.annual.total && p.row.annual.target">{{ p.row.annual.progress }}</b>
              </div>
              <q-linear-progress v-if="p.row.annual.total && p.row.annual.target" rounded class="q-mt-xs" size="5px"
                :value="Math.min(1, p.row.annual.done / p.row.annual.target)" :color="p.row.annual.state === '완료' ? 'positive' : 'primary'" />
            </q-td>
          </template>
          <template #body-cell-total="p">
            <q-td :props="p" class="registered">
              <span class="mobile-label">스케줄</span>{{ p.row.total }}건
              <span v-if="month !== null && p.row.expected" class="muted">예상 {{ p.row.expected }}건</span>
              <div v-if="p.row.linked" class="muted rule-text">
                <span v-if="!p.row.rules.length || p.row.direct">{{ p.row.type }}</span>
                <div v-for="rule in p.row.rules" :key="rule.id">
                  <q-icon name="repeat" aria-label="반복업무" /> {{ rule.schedule }}
                </div>
              </div>
            </q-td>
          </template>
          <template #body-cell-next="p">
            <q-td :props="p" class="deadline">
              <q-btn v-if="p.row.next" dense no-caps flat :label="dDayLabel(p.row.next.due, today)"
                :color="(daysUntil(p.row.next.due, today) ?? 0) < 0 ? 'negative' : 'primary'" @click.stop="openIssue(p.row.next)">
                <q-tooltip>{{ p.row.next.due }} · {{ p.row.next.title }}</q-tooltip>
              </q-btn>
              <span v-else class="muted">—</span>
            </q-td>
          </template>
          <template #body-cell-state="p">
            <q-td :props="p" class="status">
              <q-badge :color="colorFor(p.row)">{{ workLabel(p.row.state) }}</q-badge>
              <div v-if="!p.row.active" class="muted">미사용</div>
              <div v-if="p.row.missing" class="text-negative">미생성 {{ p.row.missing }}건</div>
            </q-td>
          </template>
          <template #body-cell-detail="p">
            <q-td :props="p" class="detail-cell">
              <q-btn dense flat no-wrap class="view-detail" label="상세 보기" icon-right="chevron_right"
                aria-haspopup="dialog" :aria-describedby="'annual-title-' + p.row.id" @click.stop="selected = p.row.id" />
            </q-td>
          </template>
        </q-table>
      </q-card>
    </template>
    <IssueDetailDialog v-if="issue" :model-value="true" :project-id="issue.projectId" :issue="issue"
      @update:model-value="closeIssue" />
    <q-dialog v-else ref="workDialog" :model-value="!!detail || view === 'new'" :aria-label="panelNames[view]"
      @update:model-value="panel?.cancel()">
      <AnnualWorkEditor v-if="view === 'new' || (view === 'edit' && detail)" ref="panel"
        :original="detail" :year="year" :month="month" :categories="categories" @saved="saved" @close="back" />
      <AnnualWorkLinks v-else-if="view === 'templates' && detail" ref="panel"
        :works="data" :work="detail" @changed="changed" @close="back" />
      <ReportIssueCreateDialog v-else-if="view === 'issues' && detail" ref="panel"
        embedded :model-value="true" :annual-work="detail" @update:model-value="back" @created="reload" @updated="reload" />
      <AnnualWorkDetail v-else-if="detail" ref="panel" :row="detail" :today="today" :created="justCreated" @close="selected = ''"
        @changed="reload" @issue="openIssue" @add="view = $event" @edit="view = 'edit'" />
    </q-dialog>
  </q-page>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { useQuasar, type QDialog, type QTableProps } from 'quasar'
import { getIssue, type Issue } from 'src/services/pm/issue'
import IssueDetailDialog from './components/IssueDetailDialog.vue'
import ReportIssueCreateDialog from './components/ReportIssueCreateDialog.vue'
import { copyWork, listAnnualWork, type AnnualIssue, type AnnualWork } from 'src/services/pm/annualWork'
import { fmtDateKst, getCalendarMonthKst } from 'src/utils/time/kst'
import { dateStringDayKey, dDayLabel, daysUntil } from 'src/utils/time/dday'
import { counts, monthlyWork, percent, stateColors, summarize, workLabel, workMonths, type WorkRow } from 'src/utils/pm/annualWork'
import { exportAnnual } from 'src/utils/pm/annualExport'
import { getErrorMessage } from 'src/utils/http/error'
import AnnualWorkEditor from './components/AnnualWorkEditor.vue'
import AnnualWorkLinks from './components/AnnualWorkLinks.vue'
import AnnualWorkDetail from './components/AnnualWorkDetail.vue'

const $q = useQuasar()
const panelNames = { detail: '연간 업무 상세', new: '연간 업무 등록', edit: '연간 업무 수정', templates: '반복업무 연결', issues: '스케줄 추가' }
const view = ref<keyof typeof panelNames>('detail')
const workDialog = ref<QDialog>()
const panel = ref<{ cancel: () => void }>()
watch(view, () => workDialog.value?.focus(), { flush: 'post' })
const issue = ref<Issue>()
const now = () => dateStringDayKey(fmtDateKst(new Date().toISOString()))!
const today = ref(now())
const year = ref(getCalendarMonthKst().year)
const years = computed(() => Array.from({ length: 21 }, (_, i) => year.value + 10 - i).filter(y => y >= 1901 && y <= 9998))
const data = ref<AnnualWork[]>([])
const month = ref<number | null>(null)
const currentMonth = computed(() => {
  const date = new Date(today.value)
  return date.getUTCFullYear() === year.value ? date.getUTCMonth() + 1 : null
})
const annualRows = computed(() => data.value.map(work => summarize(work, today.value)))
const periods = [
  { month: null, label: '연간 전체' },
  { month: 0, label: '월 미정' },
  ...Array.from({ length: 12 }, (_, i) => ({ month: i + 1, label: (i + 1) + '월' })),
]
const monthLabel = computed(() => periods.find(option => option.month === month.value)?.label ?? '연간 전체')
const periodLabel = computed(() => month.value === null ? '연간' : monthLabel.value)
const rows = computed(() => {
  const m = month.value
  return annualRows.value.filter(row => m === null || workMonths(row).has(m))
    .map(row => ({ ...(m === null ? row : monthlyWork(row, m, today.value)), annual: row }))
})
const categories = computed(() => [...new Set(rows.value.map(r => r.category))])
const owners = computed(() => Array.from(new Map(rows.value.map(r => [r.ownerId, r.owner])), ([value, label]) => ({ value, label })))
const selected = ref('')
const detail = computed(() => annualRows.value.find(r => r.id === selected.value))
const justCreated = ref(false)
watch(selected, id => {
  view.value = 'detail'
  if (!id) justCreated.value = false
})
const linked = computed(() => rows.value.filter(r => r.linked).length)
const late = computed(() => rows.value.filter(r => r.delayed).length)
const summary = computed(() => counts(rows.value.flatMap(r => r.issues), today.value))
const pagination = ref({ page: 1, rowsPerPage: 20 })
const expanded = ref(false)
const scope = ref('전체 업무')
const scopes = computed(() => [
  { label: '전체 업무', count: rows.value.length, icon: 'assignment' },
  { label: '미등록', count: rows.value.length - linked.value, icon: 'event_busy' },
  { label: '지연', count: late.value, icon: 'schedule' },
  { label: '완료', count: rows.value.filter(r => r.state === '완료').length, icon: 'task_alt' },
])
const query = ref('')
const category = ref<string | null>(null)
const owner = ref<string | null>(null)
const state = ref<string | null>(null)
const type = ref<string | null>(null)
const deadline = ref<string | null>(null)
const usage = ref<string | null>(null)
const activeFilters = computed(() => [
  { label: '분류', main: true, value: category.value, clear: () => { category.value = null } },
  { label: '담당자', main: true, value: owners.value.find(o => o.value === owner.value)?.label, clear: () => { owner.value = null } },
  { label: '상태', main: true, value: workLabel(state.value ?? ''), clear: () => { state.value = null } },
  { label: '연결', value: workLabel(type.value ?? ''), clear: () => { type.value = null } },
  { label: 'D-Day', value: deadline.value, clear: () => { deadline.value = null } },
  { label: '사용 여부', value: usage.value, clear: () => { usage.value = null } },
].filter(f => f.value))
const filterCount = computed(() => activeFilters.value.length)
const hasFilters = computed(() => !!query.value || !!filterCount.value || scope.value !== '전체 업무')
function matchesScope(row: WorkRow) {
  switch (scope.value) {
    case '완료': return row.state === '완료'
    case '미등록': return !row.linked
    case '지연': return !!row.delayed
    default: return true
  }
}
const filtered = computed(() => rows.value.filter(r =>
  matchesScope(r) && (!query.value || r.name.toLowerCase().includes(query.value.trim().toLowerCase()))
  && (!category.value || category.value === r.category)
  && (!owner.value || owner.value === r.ownerId)
  && (!state.value || state.value === r.state)
  && matchesLink(r)
  && (!deadline.value || (deadline.value === '지연' ? r.delayed : r.soon))
  && (!usage.value || r.active === (usage.value === '사용'))))
const needsSchedule = computed(() => filtered.value.some(r => r.editable && r.active && !r.linked))
function matchesLink(row: WorkRow) {
  if (type.value === '지난 회차 미생성') return row.missing > 0
  if (type.value === '스케줄 0건') return !row.restricted && !row.total
  return !type.value || row.type.includes(type.value)
}
function reset() {
  scope.value = '전체 업무'
  query.value = ''
  category.value = owner.value = state.value = type.value = deadline.value = usage.value = null
}
function selectScope(label: string) {
  scope.value = scope.value === label ? '전체 업무' : label
  state.value = type.value = deadline.value = null
}
watch([query, category, owner, state, type, deadline, usage, scope, year, month], () => { pagination.value.page = 1 })
function colorFor(row: WorkRow) { return stateColors[row.state] }

const visibleColumns = computed(() => [
  'name', 'category', 'owner', 'progress', 'state', 'detail',
  ...(linked.value ? ['total'] : []),
  ...(rows.value.some(r => r.next) ? ['next'] : []),
])
const columns = computed<NonNullable<QTableProps['columns']>>(() => [
  { name: 'name', label: '업무명', field: 'name', sortable: true, align: 'left' },
  { name: 'category', label: '업무 분류', field: 'category', align: 'left', sortable: true },
  { name: 'owner', label: '관리 담당자', field: 'owner', align: 'left', sortable: true },
  { name: 'total', label: month.value ? periodLabel.value + ' 스케줄' : '스케줄', field: 'total', align: 'left', sortable: true },
  { name: 'progress', label: '연간 완료 / 목표', align: 'left',
    field: ({ annual }: { annual: WorkRow }) => annual.target ? annual.done / annual.target : annual.done, sortable: true },
  { name: 'next', label: 'D-Day', field: (r: WorkRow) => r.next?.due, align: 'center', sortable: true },
  { name: 'state', label: month.value ? periodLabel.value + ' 상태' : '진행 상태', field: 'state', align: 'center', sortable: true },
  { name: 'detail', label: '', field: 'id', align: 'right' },
])

const loading = ref(false)
const error = ref('')
const copying = ref(false)
const exporting = ref(false)
let request = 0
let createdId = ''
async function reload() {
  const id = ++request
  loading.value = true
  try {
    const result = await listAnnualWork(year.value)
    if (id !== request) return
    data.value = result
    error.value = ''
    today.value = now()
    if (!detail.value) selected.value = ''
  } catch (e) {
    if (id === request) error.value = getErrorMessage(e, '연간 업무 조회에 실패했습니다.')
  } finally {
    if (id === request) {
      loading.value = false
      if (createdId) openCreatedWork()
    }
  }
}
// 연도를 바꿔 등록한 경우에도 새 목록을 읽을 때까지 같은 창을 유지한다.
function openCreatedWork() {
  const work = annualRows.value.find(r => r.id === createdId)
  createdId = ''
  back()
  if (!work) {
    $q.notify({ type: 'warning', message: '업무는 등록됐지만 상세를 열지 못했습니다. 목록을 새로고침하세요.' })
    return
  }
  if (month.value !== null && !workMonths(work).has(month.value)) month.value = null
  selected.value = work.id
  justCreated.value = true
}
function back() { view.value = 'detail' }
function changed() {
  back()
  void reload()
}
function saved(y: number, id?: string) {
  if (view.value === 'new' && id) {
    createdId = id
    reset()
  } else {
    if (!id) selected.value = ''
    back()
  }
  if (y !== year.value) { month.value = null; year.value = y }
  else void reload()
}
function copy() {
  const to = year.value
  $q.dialog({ title: '전년도 업무 복사', cancel: '취소', ok: '복사',
    message: `${to - 1}년 업무를 ${to}년으로 복사합니다. 사용 중인 업무의 활성 반복 규칙은 그대로 연결합니다. 일회성 일정과 전년도 완료 내역은 복사하지 않습니다. 이미 등록된 업무는 건너뜁니다.`,
  }).onOk(() => {
    copying.value = true
    void copyWork(to).then(r => {
      if (!r.copied) {
        $q.notify({ message: r.skipped ? '이미 등록됐거나 접근 권한이 없어 복사한 업무가 없습니다.' : `${to - 1}년에 복사할 업무가 없습니다.` })
      } else {
        $q.notify({ type: 'positive', message: `${r.copied}개 복사, ${r.skipped}개 건너뜀` })
        if (year.value === to) {
          month.value = null
          reset()
        }
      }
      return reload()
    }).catch(e => $q.notify({ type: 'negative', message: getErrorMessage(e, '복사에 실패했습니다.') }))
      .finally(() => { copying.value = false })
  })
}
async function download() {
  exporting.value = true
  try { await exportAnnual(filtered.value.map(row => row.annual), year.value, today.value) }
  catch (e) { $q.notify({ type: 'negative', message: getErrorMessage(e, '엑셀 다운로드에 실패했습니다.') }) }
  finally { exporting.value = false }
}
let issueRequest = 0
async function openIssue(item: AnnualIssue) {
  const token = ++issueRequest
  const origin = selected.value
  try {
    const result = await getIssue(item.projectId, item.id)
    if (token === issueRequest && selected.value === origin && view.value === 'detail') issue.value = result
  } catch {
    if (token !== issueRequest || origin !== selected.value) return
    $q.notify({ type: 'negative', message: '스케줄을 열 수 없습니다. 접근 권한과 삭제 여부를 확인하세요.' })
  }
}
function closeIssue() {
  issue.value = undefined
  void reload()
}

watch(month, reset)
watch(year, () => {
  reset()
  data.value = []
  selected.value = ''
  void reload()
}, { immediate: true })
function refreshVisible() {
  if (!document.hidden && !loading.value) void reload()
}
let timer: number
onMounted(() => {
  document.addEventListener('visibilitychange', refreshVisible)
  timer = window.setInterval(() => { if (today.value !== now()) refreshVisible() }, 60000)
})
onUnmounted(() => {
  clearInterval(timer)
  document.removeEventListener('visibilitychange', refreshVisible)
})
</script>

<style scoped>
.annual-page { container-type: inline-size; font-variant-numeric: tabular-nums; }
.annual-page :deep(.q-btn .q-icon) { font-size: 18px; }
.period-picker, .list-header, .filters, .applied {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--bo-secondary);
}
.period-picker {
  gap: 4px;
  padding-inline: 3px;
  border: 1px solid var(--bo-border-strong);
  background: var(--bo-surface);
  border-radius: var(--bo-control-radius);
  font-weight: 600;
}
.period-picker :deep(.q-field__control), .period-picker :deep(.q-field__marginal) { height: 36px; }
.period-picker :deep(.q-field__append) { padding: 0; }
.period-picker .month-trigger { min-width: 88px; min-height: 36px; color: var(--bo-text); }
.period-picker .month-trigger .q-icon { color: var(--bo-muted); }
.month-options {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  width: min(256px, 88vw);
  padding: 6px;
  gap: 4px;
}
.month-options button {
  grid-column: span 2;
  min-height: 40px;
  font-size: 14px;
  color: var(--bo-secondary);
  border-radius: var(--bo-control-radius);
}
.month-options button:nth-child(-n+2) { grid-column: span 3; font-weight: 600; }
.month-options button:hover { background: var(--bo-surface-subtle); }
.month-options button[aria-current] { text-decoration: underline; text-underline-offset: 5px; }
.month-options button[aria-pressed="true"] { background: var(--bo-accent-soft); color: var(--bo-accent-ink); font-weight: 700; }
.month-options button:focus-visible { outline-offset: -2px; }
@media (pointer: coarse) {
  .month-options button { min-height: 44px; }
}
.plan { color: var(--bo-accent-ink); margin-right: 6px; }
.fulfilled { color: var(--bo-success); }
.summary { display: grid; grid-template-columns: 3fr 2fr; align-items: center; overflow: hidden; }
.summary-options { display: grid; grid-template-columns: repeat(4, 1fr); padding: 0 12px; }
button { font: inherit; color: inherit; background: none; border: none; padding: 0; cursor: pointer; }
.summary-options button {
  padding: 18px 8px 16px;
  border-bottom: 3px solid transparent;
  color: var(--bo-secondary);
  font-size: 13px;
  font-weight: 550;
}
.summary-options button:hover { background: var(--bo-surface-subtle); }
.summary-options button:focus-visible { outline-offset: -4px; }
.summary-options span { display: flex; align-items: center; justify-content: center; gap: 6px; }
.summary-options strong { display: block; margin-top: 5px; font-size: 26px; line-height: 1.2; }
.summary-options button[aria-pressed="true"] { border-color: var(--q-primary); color: var(--q-primary); }
.summary-options .has-delay strong { color: var(--q-negative); }
body.body--dark .annual-page { --q-negative: #fda29b; }
body.body--dark .summary-options button[aria-pressed="true"],
body.body--dark .annual-page :deep(.text-primary) { color: var(--bo-accent-ink) !important; }
.summary > .schedules:last-child {
  display: grid;
  gap: 9px;
  border-left: 1px solid var(--bo-border);
  border-radius: 0;
  padding: 0 28px;
  font-size: 13px;
  color: var(--bo-secondary);
}
.schedule-title, .schedule-counts { display: flex; align-items: baseline; }
.schedule-title { justify-content: space-between; font-weight: 600; }
.schedule-title b { font-size: 16px; margin-left: 4px; }
.schedule-title span + span b { color: var(--bo-accent-ink); }
.schedule-counts { gap: 20px; color: var(--bo-muted); }
.schedule-counts b { color: var(--bo-text); margin-left: 4px; }
.summary > .schedules.hint { gap: 4px; line-height: 1.55; word-break: keep-all; }
.hint strong { color: var(--bo-text); font-size: 14px; }
.list-hint { color: var(--bo-muted); font-size: 13px; margin-left: 8px; word-break: keep-all; }
.list-header { padding: 12px 16px 0 20px; }
.list-header h2 { margin: 0; font-size: 16px; font-weight: 650; line-height: 1.5; color: var(--bo-text); }
.list-header h2 span { margin-left: 4px; font-size: 13px; font-weight: 550; color: var(--bo-muted); }
.filters { padding: 12px 20px 16px; flex-wrap: wrap; gap: 10px; }
.filters .q-field { min-width: 0; flex: 1 1 125px; }
.filters .search { flex: 2 1 200px; }
.filters .filter-toggle { min-height: 40px; }
.more-filters { display: flex; flex-basis: 100%; gap: 10px; }
.applied { flex-basis: 100%; flex-wrap: wrap; gap: 4px; }
.applied:where(:not(:has(.q-chip:not(.compact-only)))) { display: none; }
.compact-only, .mobile-label { display: none; }
.applied .q-chip { background: var(--bo-accent-soft); color: var(--bo-accent-ink); margin: 0; }
.muted, .mobile-label { font-size: 12px; color: var(--bo-muted); }
.empty { display: grid; justify-items: center; gap: 8px; padding: 48px 16px; color: var(--bo-muted); text-align: center; }
.empty strong { color: var(--bo-text); font-size: 15px; }
.start { padding-block: clamp(48px, 11vh, 112px); word-break: keep-all; }
.start h2 { margin: 8px 0 0; font-size: 19px; line-height: 1.45; color: var(--bo-text); font-weight: 700; }
.start p { margin: 0; line-height: 1.7; }
.start-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px; margin-top: 16px; color: var(--bo-secondary); }
.works :deep(th), .works :deep(td) { padding-inline: 12px; }
.works :deep(th:first-child), .works :deep(td:first-child) { padding-left: 20px; }
.works :deep(td) { height: 68px; color: var(--bo-secondary); }

.work-name { width: 33%; max-width: 1px; }
@container (min-width: 901px) {
  .unlinked .work-name { width: 38%; }
  .works .detail-cell { width: 1%; }
}
.work-title {
  display: block;
  text-align: left;
  white-space: normal;
  word-break: keep-all;
  overflow-wrap: anywhere;
  color: var(--bo-text);
  font-size: 14px;
  font-weight: 650;
}
.work-name .muted, .rule-text { margin-top: 4px; }
.rule-text { word-break: keep-all; }
.works .category, .works .owner, .works .rule-text { white-space: normal; overflow-wrap: anywhere; max-width: 150px; }
.goal-label { display: flex; gap: 12px; justify-content: space-between; }
.goal-label > b { color: var(--bo-accent-ink); }
.registered > span.muted { margin-left: 4px; }
.rule-text .q-icon { font-size: 14px; }
.status .q-badge { padding: 3px 8px; border-radius: 6px; }
.detail-cell .view-detail { color: var(--bo-accent-ink); width: max-content; min-height: 36px; font-size: 13px; }
.view-detail:hover, .view-detail:focus-visible { background: var(--bo-accent-soft); }
.view-detail :deep(.q-icon.on-right) { margin-left: 0; }
@container (max-width: 1099px) {
  .summary > .schedules:last-child { padding-inline: 16px; }
  .works :deep(th), .works :deep(td) { padding-inline: 8px; }
  .work-name { width: 30%; }
}
@container (max-width: 900px) {
  .list-header { flex-wrap: wrap; }
  .list-hint { order: 1; margin-left: 0; flex-basis: 100%; }
  .more-filters { display: contents; }
  .filters .q-select { display: none; }
  .filters.expanded .q-select { display: flex; order: 1; flex: 1 1 30%; }
  .filters .search { flex-basis: 57%; }
  .filters .applied, .applied .compact-only { display: flex; }
  .works :deep(thead) { display: none; }
  .works :deep(table), .works :deep(tbody) { display: block; }
  .works :deep(tbody tr) {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    grid-template-areas: 'name state' 'category owner' 'progress deadline' 'total detail';
    align-items: center;
    gap: 8px;
    height: auto;
    border-top: 1px solid var(--bo-border);
    padding: 16px;
  }
  .works :deep(tbody tr td) { height: auto; padding: 0; border: 0; width: auto; max-width: none; min-width: 0; text-align: left; }
  .works :deep(td::before) { display: none; }
  .works.unlinked :deep(tbody tr) {
    grid-template-areas: 'name state' 'category owner' 'progress detail';
  }
  .works :deep(tbody tr td.work-name:first-child) { grid-area: name; padding-left: 0; width: auto; }
  .work-name .muted:not(:has(.plan)), .work-description, .deadline .muted { display: none; }
  .works .category { grid-area: category; }
  .works .owner { grid-area: owner; text-align: right; max-width: 45cqi; }
  .works .status { grid-area: state; text-align: right; }
  .works .goal { grid-area: progress; display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
  .goal .q-linear-progress { max-width: 110px; margin: 0; }
  .works .deadline { grid-area: deadline; text-align: right; }
  .works .registered { grid-area: total; white-space: normal; }
  .works .mobile-label { display: inline; margin-right: 4px; }
  .works .detail-cell { grid-area: detail; justify-self: end; margin-right: -8px; }
}
@media (pointer: coarse) {
  .detail-cell .view-detail { min-height: 44px; }
}
@container (max-width: 690px) {
  .summary { grid-template-columns: 1fr; }
  .summary-options { padding: 0 4px; }
  .summary-options button { padding: 12px 2px; }
  .summary-options strong { font-size: 22px; }
  .summary-options .q-icon, .bo-page-heading .q-space { display: none; }
  .summary > .schedules:last-child { border-left: 0; border-top: 1px solid var(--bo-border); padding: 12px 16px; gap: 6px; }
  .schedule-counts { justify-content: space-between; }
  .annual-page .bo-page-heading { align-items: center; justify-content: space-between; }
  .bo-page-heading .bo-page-actions { width: 100%; justify-content: flex-end; }
  .filters { padding: 12px; gap: 8px; }
  .filters .search { flex-basis: 40%; }
  .filters.expanded .q-select { flex-basis: 42%; }
  .list-header { padding: 10px 8px 0 12px; gap: 4px; }
  .filters .filter-toggle { padding-inline: 10px; }
  .filters .filter-toggle :deep(.on-right), .goal .q-linear-progress { display: none; }
}
@container (max-width: 389px) {
  .period-picker { padding-left: 8px; gap: 2px; }
  .period-picker .q-btn--round { display: none; }
}
@container (max-width: 325px) {
  .period-picker { padding-inline: 6px 1px; }
  .period-picker .month-trigger { min-width: 78px; padding-inline: 3px; }
  .filters .filter-toggle { padding-inline: 6px; }
  .filters .search { flex-basis: 32%; }
  .filters :deep(.q-field__prepend) { display: none; }
}
</style>
