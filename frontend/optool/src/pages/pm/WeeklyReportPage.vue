<template>
  <q-page class="q-pa-md bo-page weekly-report-page">

    <!-- 헤더 -->
    <div class="row items-center q-mb-md q-gutter-sm bo-page-heading">
      <div>
        <div role="heading" aria-level="1" class="text-h5 text-weight-bold bo-page-title">주간 보고</div>
        <div class="text-caption text-grey-6 bo-page-description">스케줄 관리 › 주간 보고</div>
      </div>
      <q-space />
      <HelpButton feature="weekly-report" guide-path="/pm/schedule/guide" />
      <q-btn flat icon="download" label="목록 Excel" color="positive" no-caps
        :disable="!!periodError || loading || !!loadError" :loading="exporting" @click="downloadList" />
      <q-btn v-if="authStore.me?.isAdmin" color="primary" icon="add" label="새 보고서 생성" no-caps @click="openCreate" />
    </div>

    <!-- 목록과 필터를 하나의 작업 영역으로 묶는다. -->
    <q-card flat bordered class="weekly-report-list">
      <div class="weekly-filters" role="search" aria-label="주간 보고 필터">
        <div class="weekly-filter-main">
          <q-input v-model="filter.search" class="weekly-search" aria-label="검색어" :placeholder="searchPlaceholder"
            dense outlined clearable debounce="300" maxlength="255">
            <template #prepend><q-icon name="search" size="20px" /></template>
          </q-input>
          <div class="weekly-filter-controls">
            <q-select v-model="filter.year" :options="[{ label: '전체 연도', value: null }, ...yearOptions]"
              :display-value="filter.year ? `${filter.year}년` : '전체 연도'" aria-label="연도" class="year-filter"
              dense borderless emit-value map-options options-dense />
            <q-select v-model="filter.week" :options="[{ label: '전체 주차', value: null }, ...weekOptions]"
              :display-value="filter.week ? `${filter.week}주차` : '전체 주차'" aria-label="주차" class="week-filter"
              dense borderless emit-value map-options options-dense />
            <q-btn flat no-caps icon="tune" class="weekly-more-filters" aria-label="상세 필터"
              :color="filtersExpanded || advancedChips.length ? 'primary' : undefined"
              :aria-expanded="filtersExpanded" aria-controls="weekly-filter-details"
              @click="filtersExpanded = !filtersExpanded">
              <span class="weekly-more-label">상세 필터</span>
              <q-badge v-if="advancedChips.length" :label="advancedChips.length" color="primary" class="q-ml-xs" />
              <q-tooltip>상세 필터</q-tooltip>
            </q-btn>
          </div>
        </div>

        <q-slide-transition>
          <div v-show="filtersExpanded" id="weekly-filter-details" class="weekly-filter-details">
            <div class="weekly-advanced-fields">
              <q-select v-model="filter.searchIn" :options="searchScopeOptions" label="검색 범위" class="search-scope"
                dense outlined emit-value map-options options-dense />
              <div class="weekly-date-range">
                <q-input v-model="filter.dateFrom" label="시작일" aria-label="기간 시작일" type="date" class="date-filter"
                  dense outlined clearable stack-label debounce="300" :max="filter.dateTo || '9999-12-31'"
                  min="0001-01-01" aria-describedby="weekly-period-hint" />
                <span class="weekly-date-separator" aria-hidden="true">~</span>
                <q-input v-model="filter.dateTo" label="종료일" aria-label="기간 종료일" type="date" class="date-filter"
                  dense outlined clearable stack-label debounce="300" :min="filter.dateFrom || '0001-01-01'"
                  max="9999-12-31" aria-describedby="weekly-period-hint" />
              </div>
            </div>
            <p id="weekly-period-hint" class="weekly-period-hint">선택한 기간과 겹치는 보고서를 조회합니다. 연도·주차 조건도 함께 적용됩니다.</p>
          </div>
        </q-slide-transition>

        <div v-if="advancedChips.length" class="weekly-active-filters" aria-label="선택한 상세 필터">
          <q-chip v-for="chip in advancedChips" :key="chip.key" dense removable class="weekly-active-chip"
            @remove="clearAdvancedFilter(chip.key)">
            <span>{{ chip.label }}</span>
          </q-chip>
        </div>
        <div v-if="periodError" class="weekly-period-error text-caption text-negative" role="alert">
          {{ periodError }}
          <q-btn v-if="!filtersExpanded" flat dense size="sm" color="primary" label="기간 수정" @click="filtersExpanded = true" />
        </div>
        <div class="weekly-filter-meta">
          <span class="weekly-filter-count" role="status" aria-live="polite">
            <template v-if="periodError">기간 확인 필요</template>
            <template v-else-if="loading">조회 중…</template>
            <template v-else-if="loadError">조회 실패</template>
            <template v-else>보고서 <strong>{{ reports.length }}</strong>건</template>
          </span>
          <div class="weekly-filter-actions">
            <q-btn v-if="hasFilters" flat dense no-caps size="sm" label="초기화" aria-label="필터 초기화" @click="resetFilters" />
            <q-btn flat round dense size="sm" icon="refresh" aria-label="목록 새로고침" :disable="loading || !!periodError" @click="load">
              <q-tooltip>목록 새로고침</q-tooltip>
            </q-btn>
          </div>
        </div>
      </div>

      <q-banner v-if="loadError" class="q-mx-md q-mb-md" rounded>
        {{ loadError }}
        <template #action><q-btn flat color="primary" label="다시 시도" @click="load" /></template>
      </q-banner>
      <q-separator />
      <q-table :rows="reports" :columns="columns" row-key="id" flat :loading="loading"
        v-model:pagination="pagination">
        <template #no-data>
          <div class="weekly-empty">
            <span>{{ periodError ? '조회 기간을 확인해 주세요.' : loadError ? '보고서 목록을 불러오지 못했습니다.' : hasFilters ? '조건에 맞는 보고서가 없습니다.' : '보고서가 없습니다.' }}</span>
            <q-btn v-if="hasFilters && !loadError" flat color="primary" label="필터 초기화" no-caps @click="resetFilters" />
          </div>
        </template>
        <template #body-cell-week="props">
          <q-td :props="props">
            <router-link :to="`/pm/weekly-report/${props.row.id}`" class="report-detail-link">
              {{ props.value }}
            </router-link>
          </q-td>
        </template>
        <template #body-cell-title="props">
          <q-td :props="props">
            <router-link :to="`/pm/weekly-report/${props.row.id}`" class="report-detail-link">
              {{ props.row.title }}
            </router-link>
          </q-td>
        </template>
        <template #body-cell-period="props">
          <q-td :props="props" class="text-caption">
            <router-link :to="`/pm/weekly-report/${props.row.id}`" class="report-detail-link">
              {{ props.row.startDate?.slice(0,10) }} ~ {{ props.row.endDate?.slice(0,10) }}
            </router-link>
          </q-td>
        </template>
        <template #body-cell-stats="props">
          <q-td :props="props">
            <div class="row q-gutter-xs no-wrap">
              <q-badge color="grey-6"   :label="`전체 ${props.row.stats.total}`" />
              <q-badge color="positive" :label="`완료 ${props.row.stats.completed}`" />
              <q-badge color="primary"  :label="`진행 ${props.row.stats.inProgress}`" />
              <q-badge v-if="props.row.stats.delayed" color="negative" :label="`지연 ${props.row.stats.delayed}`" />
            </div>
          </q-td>
        </template>
        <template #body-cell-rate="props">
          <q-td :props="props">
            <div class="row items-center q-gutter-xs">
              <q-linear-progress :value="props.row.stats.completionRate / 100"
                color="positive" track-color="grey-3" style="width:60px;height:6px;border-radius:4px" />
              <span class="text-caption text-weight-bold">{{ props.row.stats.completionRate }}%</span>
            </div>
          </q-td>
        </template>
        <template #body-cell-status="props">
          <q-td :props="props">
            <q-badge :color="REPORT_STATUS_COLOR[props.row.status] ?? 'grey'" :label="REPORT_STATUS_KO[props.row.status] ?? props.row.status" />
          </q-td>
        </template>
        <template #body-cell-actions="props">
          <q-td :props="props" class="q-gutter-xs">
            <q-btn flat dense icon="open_in_new" size="sm" color="primary" title="상세 보기" @click="openDetail(props.row)" />
            <q-btn flat dense icon="edit" size="sm" color="grey-7" @click="openEdit(props.row)" />
            <q-btn v-if="props.row.status === 'DRAFT' || props.row.status === 'REVIEWING'" flat dense icon="refresh" size="sm" color="teal" title="보고서 새로고침" aria-label="보고서 새로고침"
              :loading="refreshingId === props.row.id" @click="doRefresh(props.row)" />
            <q-btn flat dense icon="download" size="sm" color="positive" @click="downloadDetail(props.row.id)" />
            <q-btn flat dense icon="delete" size="sm" color="negative" @click="confirmDelete(props.row)" />
          </q-td>
        </template>
      </q-table>
    </q-card>

    <!-- 생성 다이얼로그 -->
    <q-dialog v-model="createDialog.open" no-backdrop-dismiss no-route-dismiss>
      <q-card style="width:480px; max-width:96vw">
        <q-card-section class="row items-center q-pb-none">
          <div class="text-h6">주간 보고 생성</div>
          <q-space /><q-btn flat round dense icon="close" @click="createDialog.open = false" />
        </q-card-section>
        <q-separator class="q-mt-sm" />
        <q-card-section class="q-gutter-sm">
          <div class="row q-col-gutter-sm">
            <div class="col-6">
              <q-input v-model.number="createForm.report_year" label="연도 *" type="number" outlined dense
                @update:model-value="createForm.title = defaultTitle(createForm.report_year, createForm.report_week)" />
            </div>
            <div class="col-6">
              <q-input v-model.number="createForm.report_week" label="주차 *" type="number" outlined dense
                @update:model-value="createForm.title = defaultTitle(createForm.report_year, createForm.report_week)" />
            </div>
            <div class="col-12">
              <div class="text-caption text-grey-6">기간: {{ createDateRange }}</div>
            </div>
            <div class="col-12">
              <q-input v-model="createForm.title" label="제목 *" outlined dense />
            </div>
            <div class="col-12">
              <q-input v-model="createForm.department" label="부서" outlined dense />
            </div>
          </div>
        </q-card-section>
        <q-separator />
        <q-card-actions align="right" class="q-pa-md">
          <q-btn flat label="취소" no-caps @click="createDialog.open = false" />
          <q-btn color="primary" label="생성 (자동 집계)" :loading="createDialog.loading" no-caps @click="submitCreate" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- 수정 다이얼로그 -->
    <q-dialog v-model="editDialog.open" no-backdrop-dismiss no-route-dismiss>
      <q-card style="width:480px; max-width:96vw">
        <q-card-section class="row items-center q-pb-none">
          <div class="text-h6">보고서 수정</div>
          <q-space /><q-btn flat round dense icon="close" @click="editDialog.open = false" />
        </q-card-section>
        <q-separator class="q-mt-sm" />
        <q-card-section class="q-gutter-sm">
          <q-input v-model="editForm.title" label="제목" outlined dense />
          <q-input v-model="editForm.department" label="부서" outlined dense />
          <q-input v-model="editForm.admin_comment" label="관리자 코멘트" outlined dense
            type="textarea" :rows="4"
            hint="이슈 집계 외에 관리자가 추가할 내용을 입력하세요." />
        </q-card-section>
        <q-separator />
        <q-card-actions align="right" class="q-pa-md">
          <q-btn flat label="취소" no-caps @click="editDialog.open = false" />
          <q-btn color="primary" label="저장" :loading="editDialog.loading" no-caps @click="submitEdit" />
        </q-card-actions>
      </q-card>
    </q-dialog>

  </q-page>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Notify, Dialog } from 'quasar'
import { api } from 'boot/axios'
import {
  listWeeklyReports, createWeeklyReport, updateWeeklyReport,
  deleteWeeklyReport, getWeeklyReport,
  type WeeklyReport, type WeeklyReportCreate, type WeeklyReportListParams, type WeeklyReportSearchScope,
} from 'src/services/pm/reports'
import { getErrorMessage } from 'src/utils/http/error'
import { useAuthStore } from 'src/stores/auth'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

// ── 보고서 상태 ────────────────────────────────────────────────────────
const REPORT_STATUS_KO: Record<string, string> = { DRAFT: '초안', REVIEWING: '검토중', CONFIRMED: '확정' }
const REPORT_STATUS_COLOR: Record<string, string> = { DRAFT: 'grey-6', REVIEWING: 'orange', CONFIRMED: 'positive' }

// ── 상태 ──────────────────────────────────────────────────────────────
const now = new Date()
const reports = ref<WeeklyReport[]>([])
const loading = ref(false)
const loadError = ref('')
const exporting = ref(false)
const pagination = ref({ page: 1, rowsPerPage: 15, sortBy: null, descending: false })
const refreshingId = ref<string | null>(null)
type ReportFilters = {
  year: number | null
  week: number | null
  search: string | null
  searchIn: WeeklyReportSearchScope
  dateFrom: string | null
  dateTo: string | null
}

function routeFilter(): ReportFilters {
  const year = typeof route.query.year === 'string' ? Number(route.query.year) : NaN
  const week = typeof route.query.week === 'string' ? Number(route.query.week) : NaN
  return {
    year: Number.isInteger(year) && year >= 1 && year <= 9999 ? year : now.getFullYear(),
    week: Number.isInteger(week) && week >= 1 && week <= 53 ? week : null,
    search: '', searchIn: 'all', dateFrom: null, dateTo: null,
  }
}
const filter = ref<ReportFilters>(routeFilter())
const filtersExpanded = ref(false)
const weekOptions = Array.from({ length: 53 }, (_, i) => ({ label: `${i + 1}주차`, value: i + 1 }))
const searchScopeOptions = [
  { value: 'all', label: '제목+내용' },
  { value: 'title', label: '제목' },
  { value: 'content', label: '내용' },
]
const searchPlaceholder = computed(() => ({ all: '제목 또는 내용 입력', title: '제목 일부 입력', content: '보고서 내용 입력' })[filter.value.searchIn])
const hasFilters = computed(() => !!(filter.value.year || filter.value.week || filter.value.search?.trim()
  || filter.value.dateFrom || filter.value.dateTo || filter.value.searchIn !== 'all'))
const periodError = computed(() => {
  const { dateFrom, dateTo } = filter.value
  for (const date of [dateFrom, dateTo]) {
    if (!date) continue
    const parsed = new Date(`${date}T00:00:00Z`)
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date < '0001-01-01'
      || !Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== date) {
      return '올바른 날짜를 입력해 주세요.'
    }
  }
  return dateFrom && dateTo && dateFrom > dateTo ? '시작일은 종료일보다 늦을 수 없습니다.' : ''
})
type AdvancedFilterKey = 'searchIn' | 'period'
const advancedChips = computed<{ key: AdvancedFilterKey; label: string }[]>(() => {
  const chips: { key: AdvancedFilterKey; label: string }[] = []
  const f = filter.value
  if (f.searchIn !== 'all') chips.push({ key: 'searchIn', label: `검색 범위: ${f.searchIn === 'title' ? '제목' : '내용'}` })
  if (f.dateFrom || f.dateTo) chips.push({ key: 'period', label: `기간: ${f.dateFrom || '제한 없음'} ~ ${f.dateTo || '제한 없음'}` })
  return chips
})
function clearAdvancedFilter(key: AdvancedFilterKey) {
  if (key === 'searchIn') filter.value.searchIn = 'all'
  else { filter.value.dateFrom = null; filter.value.dateTo = null }
}

const filterParams = computed<WeeklyReportListParams>(() => ({
  ...(filter.value.year ? { year: filter.value.year } : {}),
  ...(filter.value.week ? { week: filter.value.week } : {}),
  ...(filter.value.search?.trim() ? { search: filter.value.search.trim(), search_in: filter.value.searchIn } : {}),
  ...(filter.value.dateFrom ? { date_from: filter.value.dateFrom } : {}),
  ...(filter.value.dateTo ? { date_to: filter.value.dateTo } : {}),
}))
function resetFilters() {
  filter.value = { year: null, week: null, search: '', searchIn: 'all', dateFrom: null, dateTo: null }
}

const yearOptions = computed(() => [...new Set([
  ...Array.from({ length: 5 }, (_, i) => now.getFullYear() - i),
  ...(filter.value.year ? [filter.value.year] : []),
])].sort((a, b) => b - a).map(y => ({ label: `${y}년`, value: y })))

// ── 테이블 컬럼 ───────────────────────────────────────────────────────
const columns = [
  { name: 'week',    label: '주차',      field: (r: WeeklyReport) => `${r.reportYear}년 ${r.reportWeek}주차`, align: 'left'   as const, sortable: true },
  { name: 'period',  label: '기간',      field: 'startDate',  align: 'left'   as const },
  { name: 'title',   label: '제목',      field: 'title',      align: 'left'   as const, sortable: true },
  { name: 'status',  label: '상태',      field: 'status',     align: 'center' as const },
  { name: 'stats',   label: '업무 현황', field: 'stats',      align: 'left'   as const },
  { name: 'rate',    label: '완료율',    field: (r: WeeklyReport) => r.stats.completionRate, align: 'left' as const, sortable: true },
  { name: 'createdByName', label: '작성자', field: 'createdByName', align: 'left' as const },
  { name: 'actions', label: '',          field: 'id',         align: 'center' as const },
]

// ── 주차 → 날짜 범위 계산 (ISO 8601) ─────────────────────────────────
function weekToDateRange(year: number, week: number): { start: string; end: string } {
  // toISOString()은 UTC 변환 후 슬라이스하므로 KST(+9)에서 날짜가 하루 밀릴 수 있음.
  // 로컬 날짜 컴포넌트를 직접 포맷하여 시간대 오프셋 영향을 차단.
  const fmt = (d: Date) => {
    const yyyy = d.getFullYear()
    const mm   = String(d.getMonth() + 1).padStart(2, '0')
    const dd   = String(d.getDate()).padStart(2, '0')
    return `${yyyy}-${mm}-${dd}`
  }
  const jan4 = new Date(year, 0, 4)
  const dayOfWeek = jan4.getDay() || 7
  const week1Mon = new Date(jan4)
  week1Mon.setDate(jan4.getDate() - (dayOfWeek - 1))
  const monday = new Date(week1Mon)
  monday.setDate(week1Mon.getDate() + (week - 1) * 7)
  const sunday = new Date(monday)
  sunday.setDate(monday.getDate() + 6)
  return { start: fmt(monday), end: fmt(sunday) }
}

function getCurrentWeekInfo() {
  const d = new Date()
  const day = d.getDay() || 7
  d.setDate(d.getDate() + 4 - day)
  const yearStart = new Date(d.getFullYear(), 0, 1)
  const weekNum = Math.ceil(((d.valueOf() - yearStart.valueOf()) / 86400000 + 1) / 7)
  const { start, end } = weekToDateRange(d.getFullYear(), weekNum)
  return { year: d.getFullYear(), week: weekNum, start, end }
}

function defaultTitle(year: number, week: number) {
  return `${year}년 ${week}주차 주간 보고`
}

// ── 생성 ──────────────────────────────────────────────────────────────
const createDialog = ref({ open: false, loading: false })
const createForm = ref({ report_year: now.getFullYear(), report_week: 1, title: '', department: '' })

const createDateRange = computed(() => {
  const { start, end } = weekToDateRange(createForm.value.report_year, createForm.value.report_week)
  return `${start} ~ ${end}`
})

function openCreate() {
  const { year, week } = getCurrentWeekInfo()
  createForm.value = { report_year: year, report_week: week, title: defaultTitle(year, week), department: '' }
  createDialog.value = { open: true, loading: false }
}

async function submitCreate() {
  if (!createForm.value.title) {
    Notify.create({ type: 'warning', message: '제목을 입력해주세요.' })
    return
  }
  createDialog.value.loading = true
  const { start, end } = weekToDateRange(createForm.value.report_year, createForm.value.report_week)
  const payload: WeeklyReportCreate = {
    report_year: createForm.value.report_year,
    report_week: createForm.value.report_week,
    start_date: start,
    end_date: end,
    title: createForm.value.title,
    ...(createForm.value.department ? { department: createForm.value.department } : {}),
  }
  try {
    await createWeeklyReport(payload)
    Notify.create({ type: 'positive', message: '보고서가 생성되었습니다.' })
    createDialog.value.open = false
    await load()
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '생성 실패') })
  } finally {
    createDialog.value.loading = false
  }
}

// ── 수정 ──────────────────────────────────────────────────────────────
const editDialog = ref({ open: false, loading: false, editId: '' })
const editForm = ref({ title: '', department: '', admin_comment: '' })

function openEdit(r: WeeklyReport) {
  editForm.value = {
    title: r.title, department: r.department ?? '',
    admin_comment: r.adminComment ?? '',
  }
  editDialog.value = { open: true, loading: false, editId: r.id }
}

async function submitEdit() {
  editDialog.value.loading = true
  try {
    await updateWeeklyReport(editDialog.value.editId, {
      title: editForm.value.title,
      ...(editForm.value.department    ? { department:    editForm.value.department    } : {}),
      ...(editForm.value.admin_comment ? { admin_comment: editForm.value.admin_comment } : {}),
    })
    Notify.create({ type: 'positive', message: '저장되었습니다.' })
    editDialog.value.open = false
    await load()
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '저장 실패') })
  } finally {
    editDialog.value.loading = false
  }
}

// ── 재집계 ────────────────────────────────────────────────────────────
async function doRefresh(r: WeeklyReport) {
  refreshingId.value = r.id
  try {
    await getWeeklyReport(r.id)
    Notify.create({ type: 'positive', message: '최신 업무를 불러왔습니다.' })
    await load()
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '새로고침 실패') })
  } finally {
    refreshingId.value = null
  }
}

// ── 상세 ──────────────────────────────────────────────────────────────
function openDetail(r: WeeklyReport) {
  void router.push(`/pm/weekly-report/${r.id}`)
}

// ── 삭제 ──────────────────────────────────────────────────────────────
function confirmDelete(r: WeeklyReport) {
  Dialog.create({
    title: '삭제 확인', message: `"${r.title}"을(를) 삭제하시겠습니까?`,
    cancel: true, noBackdropDismiss: true, noRouteDismiss: true,
  }).onOk(() => {
    void (async () => {
      try {
        await deleteWeeklyReport(r.id)
        Notify.create({ type: 'positive', message: '삭제되었습니다.' })
        await load()
      } catch (e) {
        Notify.create({ type: 'negative', message: getErrorMessage(e, '삭제 실패') })
      }
    })()
  })
}

// ── Excel ──────────────────────────────────────────────────────────────
function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

async function downloadList() {
  if (periodError.value || exporting.value) return
  const params = { ...filterParams.value }
  exporting.value = true
  try {
    const res = await api.get('/pm/weekly-reports/export/list', { params, responseType: 'blob' })
    triggerDownload(res.data as Blob, `주간보고목록_${params.year ?? '전체'}년.xlsx`)
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, 'Excel 다운로드 실패') })
  } finally {
    exporting.value = false
  }
}

async function downloadDetail(id: string) {
  try {
    const res = await api.get(`/pm/weekly-reports/${id}/export`, { responseType: 'blob' })
    triggerDownload(res.data as Blob, `주간보고_${id}.xlsx`)
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, 'Excel 다운로드 실패') })
  }
}

// ── 로드 ──────────────────────────────────────────────────────────────
let loadRequest = 0
async function load() {
  const request = ++loadRequest
  reports.value = []
  loadError.value = ''
  if (periodError.value) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    const data = await listWeeklyReports(filterParams.value)
    if (request === loadRequest) reports.value = data
  } catch (e) {
    if (request === loadRequest) loadError.value = getErrorMessage(e, '보고서를 불러오지 못했습니다. 다시 시도해 주세요.')
  } finally {
    if (request === loadRequest) loading.value = false
  }
}

watch(() => [route.query.year, route.query.week], () => {
  filter.value = routeFilter()
})
watch(filter, () => {
  pagination.value.page = 1
  void load()
}, { deep: true })
onMounted(load)
onUnmounted(() => { ++loadRequest })
</script>

<style scoped>
.weekly-filters {
  padding: 16px 20px 12px;
  container: weekly-filter / inline-size;
}
.weekly-filter-main {
  display: flex;
  align-items: center;
  gap: 24px;
}
.weekly-search { flex: 1 1 280px; min-width: 0; max-width: 440px; }
.weekly-filter-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}
.weekly-filter-controls .q-select {
  padding-inline: 10px;
  border-radius: var(--bo-control-radius);
  background: var(--bo-surface-subtle);
}
.year-filter { width: 112px; }
.week-filter { width: 112px; }
.weekly-more-filters { min-height: 40px; color: var(--bo-secondary); }
.weekly-more-label { margin-left: 6px; }
.weekly-filter-details {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--bo-border);
}
.weekly-advanced-fields {
  display: grid;
  grid-template-columns: minmax(120px, 160px) minmax(340px, 400px);
  align-items: center;
  gap: 12px;
}
.weekly-date-range {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.weekly-filters .q-field { min-width: 0; }
.weekly-date-separator { color: var(--bo-muted); }
.weekly-period-hint {
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--bo-muted);
}
.weekly-active-filters { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
.weekly-active-chip {
  height: auto;
  min-height: 28px;
  max-width: 100%;
  margin: 0;
  background: var(--bo-accent-soft);
  color: var(--bo-accent-ink);
  font-size: 12px;
}
.weekly-active-chip :deep(.q-chip__content) { white-space: normal; overflow-wrap: anywhere; }
.weekly-filter-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 10px;
  min-height: 30px;
  color: var(--bo-muted);
}
.weekly-filter-actions { display: flex; align-items: center; gap: 8px; }
.weekly-filter-count { font-size: 12px; white-space: nowrap; }
.weekly-filter-count strong { color: var(--bo-text); font-variant-numeric: tabular-nums; }
.weekly-period-error { margin-top: 8px; }
.weekly-empty { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
@container weekly-filter (max-width: 720px) {
  .weekly-filter-main { flex-wrap: wrap; gap: 10px; }
  .weekly-search { flex-basis: 100%; max-width: none; }
  .weekly-filter-controls { width: 100%; margin-left: 0; }
  .weekly-more-filters { margin-left: auto; }
}
@container weekly-filter (max-width: 560px) {
  .weekly-advanced-fields { grid-template-columns: minmax(0, 1fr); }
}
@container weekly-filter (max-width: 380px) {
  .weekly-filter-controls .q-select { flex: 1 1 0; width: 0; }
  .weekly-more-filters { flex: 0 0 auto; min-width: 40px; padding-inline: 8px; }
  .weekly-more-label { display: none; }
  .weekly-date-range { grid-template-columns: minmax(0, 1fr); }
  .weekly-date-separator { display: none; }
}
@media (max-width: 599px) {
  .weekly-filters { padding: 12px; }
}
.report-detail-link {
  color: var(--bo-accent-ink);
  font-weight: 600;
  text-decoration: none;
}
.report-detail-link:hover,
.report-detail-link:focus-visible {
  text-decoration: underline;
  text-underline-offset: 3px;
}
</style>
