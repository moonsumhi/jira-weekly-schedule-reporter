<template>
  <q-page class="q-pa-md bo-page pm-dashboard-page">
    <div class="bo-page-heading">
      <div class="dashboard-title">
        <h1 class="bo-page-title">내 이슈</h1>
        <div class="filter-summary" role="status" aria-live="polite">
          <template v-if="loading">조회 중…</template>
          <template v-else-if="!loadError">미완료 <strong>{{ visibleIssueCount }}건</strong> · 마감일 빠른 순</template>
        </div>
      </div>
      <div class="issue-groups" role="group" aria-label="이슈 보기">
        <q-btn
          v-for="g in GROUPS"
          :key="g.value"
          :label="g.label"
          :aria-pressed="activeGroup === g.value"
          flat dense no-caps
          @click="activeGroup = g.value"
        />
      </div>
    </div>

    <div class="bo-filterbar dashboard-filters" role="search" aria-label="내 이슈 필터">
      <q-input
        v-model="search" class="bo-search" dense outlined clearable
        aria-label="이슈 검색" placeholder="제목 또는 이슈 키 검색" debounce="200"
      >
        <template #prepend><q-icon name="search" /></template>
      </q-input>
      <q-btn
        class="filter-toggle" dense outline no-caps icon="tune"
        :label="filterCount ? '필터 ' + filterCount : '필터'"
        :aria-expanded="filtersExpanded" aria-controls="issue-filter-options"
        :class="{ 'has-filters': filterCount }" @click="filtersExpanded = !filtersExpanded"
      />
      <div id="issue-filter-options" class="filter-options" :class="{ expanded: filtersExpanded }">
        <q-select
          v-model="filterProject" class="project-filter" :options="projectOptions"
          label="프로젝트" dense outlined clearable emit-value map-options options-dense
        >
          <template #selected-item="{ opt }">
            <span class="ellipsis" :title="opt.label">{{ opt.name }}</span>
          </template>
          <template #no-option><q-item><q-item-section>프로젝트가 없습니다.</q-item-section></q-item></template>
        </q-select>
        <q-select
          v-model="filterStatus" :options="statusOptions" label="상태"
          dense outlined clearable emit-value map-options options-dense
        />
        <q-select
          v-model="filterPriority" :options="priorityOptions" label="우선순위"
          dense outlined clearable emit-value map-options options-dense
        />
        <q-select
          v-model="filterDue" :options="dueOptions" label="마감일"
          dense outlined clearable emit-value map-options options-dense
        >
          <template #selected-item="{ opt }">
            <span :title="opt.label">{{ opt.value === 'week' ? '7일 이내' : opt.label }}</span>
          </template>
        </q-select>
        <q-btn
          class="filter-reset" flat dense no-caps icon="restart_alt" label="초기화" aria-label="필터 초기화"
          :disable="!hasFilters" @click="resetFilters"
        />
      </div>
    </div>

    <q-inner-loading :showing="loading" />

    <q-banner v-if="!loading && loadError" class="bg-negative text-white" rounded>
      {{ loadError }}
      <template #action><q-btn flat label="다시 시도" @click="load" /></template>
    </q-banner>
    <div v-else class="issue-sections" :aria-busy="loading">
      <!-- ── 담당 중 ── -->
      <q-card v-if="showAssigned" flat bordered>
        <div
          class="row items-center q-px-md q-py-sm cursor-pointer section-toggle"
          @click="assignedOpen = !assignedOpen"
        >
          <q-icon :name="assignedOpen ? 'expand_less' : 'expand_more'" color="grey-7" class="q-mr-sm" />
          <span class="text-subtitle1 text-weight-medium q-mr-sm">담당 중</span>
          <q-badge color="primary" :label="filteredAssigned.length" class="pm-dashboard-count-badge" />
        </div>
        <template v-if="assignedOpen">
          <q-separator />
          <div class="issue-table" tabindex="0" role="region" aria-label="이슈 목록">
            <!-- 헤더 -->
            <div class="issue-table-header row items-center q-px-md q-py-xs text-caption text-grey-6">
              <div class="ic-icon"></div>
              <div class="ic-key">키</div>
              <div class="ic-title">요약</div>
              <div class="ic-priority">우선순위</div>
              <div class="ic-status">상태</div>
              <div class="ic-assignee">담당자</div>
              <div class="ic-due text-right">마감일</div>
            </div>
            <q-separator />
            <!-- 빈 상태 -->
            <div v-if="filteredAssigned.length === 0" class="q-pa-lg text-grey-6 text-body2 text-center">
              {{ hasFilters ? '조건에 맞는 이슈가 없습니다.' : '이슈가 없습니다.' }}
              <q-btn v-if="hasFilters" flat no-caps color="primary" label="필터 초기화" class="q-ml-sm" @click="resetFilters" />
            </div>
            <!-- 행 -->
            <template v-for="row in assignedRows" :key="row.key">
              <div
                v-if="row.kind === 'context'"
                class="hierarchy-context-row row items-center q-px-md q-py-xs"
                :class="`hierarchy-level-${row.level}`"
              >
                <div class="ic-icon text-center">
                  <q-icon name="account_tree" color="grey-6" size="14px" />
                </div>
                <div class="ic-key">
                  <span class="text-caption text-grey-6">{{ row.projectKey }}-{{ row.number }}</span>
                </div>
                <div class="ic-title row items-center no-wrap">
                  <span class="text-body2 text-weight-medium ellipsis-text">{{ row.title }}</span>
                </div>
              </div>
              <div
                v-else
                class="issue-table-row row items-center q-px-md q-py-sm cursor-pointer"
                :class="[`hierarchy-level-${row.level}`, { 'subtask-row': row.issue.type === 'SUB_TASK' }]"
                @click="openDetail(row.issue)"
              >
              <div class="ic-icon">
                <q-icon v-if="row.level > 0" name="subdirectory_arrow_right" color="grey-5" size="16px" />
                <q-icon :name="TYPE_ICON[row.issue.type]" :color="TYPE_COLOR[row.issue.type]" size="xs" />
              </div>
              <div class="ic-key">
                <span class="text-caption text-primary text-weight-medium">
                  {{ row.issue.projectKey }}-{{ row.issue.number }}
                </span>
              </div>
              <div class="ic-title">
                <div class="row items-center no-wrap">
                  <span class="text-body2 ellipsis-text">{{ row.issue.title }}</span>
                </div>
              </div>
              <div class="ic-priority">
                <div class="row items-center q-gutter-xs no-wrap">
                  <q-icon :name="PRIORITY_ICON[row.issue.priority]" :color="PRIORITY_COLOR[row.issue.priority]" size="xs" />
                  <span class="text-caption">{{ PRIORITY_LABEL[row.issue.priority] }}</span>
                </div>
              </div>
              <div class="ic-status">
                <q-badge :color="STATUS_COLOR[row.issue.status]" :label="STATUS_LABEL[row.issue.status]" class="pm-issue-status-badge" />
              </div>
              <div class="ic-assignee">
                <span class="text-caption text-grey-7">{{ row.issue.assigneeName ?? '미배정' }}</span>
              </div>
              <div class="ic-due text-right">
                <span :class="dueDateClass(row.issue.dueDate)" class="text-caption">
                  {{ fmtDue(row.issue.dueDate) }}
                </span>
              </div>
              </div>
            </template>
          </div>
        </template>
      </q-card>

      <!-- ── 내가 만든 ── -->
      <q-card v-if="showReported" flat bordered>
        <div
          class="row items-center q-px-md q-py-sm cursor-pointer section-toggle"
          @click="reportedOpen = !reportedOpen"
        >
          <q-icon :name="reportedOpen ? 'expand_less' : 'expand_more'" color="grey-7" class="q-mr-sm" />
          <span class="text-subtitle1 text-weight-medium q-mr-sm">내가 만든</span>
          <q-badge color="teal" :label="filteredReported.length" class="pm-dashboard-count-badge" />
        </div>
        <template v-if="reportedOpen">
          <q-separator />
          <div class="issue-table" tabindex="0" role="region" aria-label="이슈 목록">
            <div class="issue-table-header row items-center q-px-md q-py-xs text-caption text-grey-6">
              <div class="ic-icon"></div>
              <div class="ic-key">키</div>
              <div class="ic-title">요약</div>
              <div class="ic-priority">우선순위</div>
              <div class="ic-status">상태</div>
              <div class="ic-assignee">담당자</div>
              <div class="ic-due text-right">마감일</div>
            </div>
            <q-separator />
            <div v-if="filteredReported.length === 0" class="q-pa-lg text-grey-6 text-body2 text-center">
              {{ hasFilters ? '조건에 맞는 이슈가 없습니다.' : '이슈가 없습니다.' }}
              <q-btn v-if="hasFilters" flat no-caps color="primary" label="필터 초기화" class="q-ml-sm" @click="resetFilters" />
            </div>
            <div
              v-for="issue in filteredReported"
              :key="issue.id"
              class="issue-table-row row items-center q-px-md q-py-sm cursor-pointer"
              @click="openDetail(issue)"
            >
              <div class="ic-icon">
                <q-icon :name="TYPE_ICON[issue.type]" :color="TYPE_COLOR[issue.type]" size="xs" />
              </div>
              <div class="ic-key">
                <span class="text-caption text-primary text-weight-medium">
                  {{ issue.projectKey }}-{{ issue.number }}
                </span>
              </div>
              <div class="ic-title">
                <span class="text-body2 ellipsis-text">{{ issue.title }}</span>
              </div>
              <div class="ic-priority">
                <div class="row items-center q-gutter-xs no-wrap">
                  <q-icon :name="PRIORITY_ICON[issue.priority]" :color="PRIORITY_COLOR[issue.priority]" size="xs" />
                  <span class="text-caption">{{ PRIORITY_LABEL[issue.priority] }}</span>
                </div>
              </div>
              <div class="ic-status">
                <q-badge :color="STATUS_COLOR[issue.status]" :label="STATUS_LABEL[issue.status]" class="pm-issue-status-badge" />
              </div>
              <div class="ic-assignee">
                <span class="text-caption text-grey-7">{{ issue.assigneeName ?? '미배정' }}</span>
              </div>
              <div class="ic-due text-right">
                <span :class="dueDateClass(issue.dueDate)" class="text-caption">
                  {{ fmtDue(issue.dueDate) }}
                </span>
              </div>
            </div>
          </div>
        </template>
      </q-card>

      <!-- ── 프로젝트 현황 ── -->
      <q-card flat bordered>
        <div
          class="row items-center q-px-md q-py-sm cursor-pointer section-toggle"
          @click="statsOpen = !statsOpen"
        >
          <q-icon :name="statsOpen ? 'expand_less' : 'expand_more'" color="grey-7" class="q-mr-sm" />
          <span class="text-subtitle1 text-weight-medium">프로젝트 현황</span>
        </div>
        <template v-if="statsOpen">
          <q-separator />
          <q-card-section>
            <div class="text-caption q-mb-sm">참여 프로젝트의 전체 이슈 현황입니다. 상태·우선순위·마감일 필터는 위 이슈 목록에 적용됩니다.</div>
            <div v-if="filteredStats.length === 0" class="text-grey-6 text-body2">표시할 참여 프로젝트가 없습니다.</div>
            <div class="row q-col-gutter-md">
              <div v-for="stat in filteredStats" :key="stat.projectId" class="col-12 col-sm-6 col-md-4">
                <q-card flat bordered>
                  <q-card-section class="q-pa-md">
                    <div class="row items-center q-mb-sm q-gutter-xs">
                      <q-badge color="primary" :label="stat.projectKey" class="pm-dashboard-project-badge" />
                      <span class="text-subtitle2">{{ stat.projectName }}</span>
                    </div>
                    <div class="row q-gutter-sm">
                      <q-badge
                        v-for="(count, status) in stat.statusCounts"
                        :key="status"
                        :color="STATUS_COLOR[status as IssueStatus]"
                        :label="`${STATUS_LABEL[status as IssueStatus]} ${count}`"
                        class="pm-issue-status-badge"
                      />
                    </div>
                  </q-card-section>
                </q-card>
              </div>
            </div>
          </q-card-section>
        </template>
      </q-card>
    </div>

    <!-- 이슈 상세 다이얼로그 -->
    <IssueDetailDialog
      v-if="detailIssue"
      v-model="detailOpen"
      :project-id="detailIssue.projectId"
      :project-key="detailIssue.projectKey ?? ''"
      :issue="detailIssue"
      @updated="load"
      @deleted="load"
      @update:model-value="!$event && load()"
    />
  </q-page>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import { api } from 'src/boot/axios'
import {
  STATUS_LABEL, STATUS_COLOR,
  TYPE_ICON, TYPE_COLOR,
  PRIORITY_ICON, PRIORITY_COLOR, PRIORITY_LABEL,
  type Issue, type IssueStatus, type IssuePriority,
} from 'src/services/pm/issue'
import IssueDetailDialog from './components/IssueDetailDialog.vue'
import { getErrorMessage } from 'src/utils/http/error'
import { fmtDateKst } from 'src/utils/time/kst'
import { buildAssignedIssueRows, compareIssueDueDates } from 'src/utils/dashboardIssues'

type ProjectStat = {
  projectId: string
  projectName: string
  projectKey: string
  statusCounts: Record<IssueStatus, number>
}

const GROUPS = [
  { label: '전체', value: 'all' as const },
  { label: '담당 중', value: 'assigned' as const },
  { label: '내가 만든', value: 'reported' as const },
]

const loading = ref(false)
const myIssues = ref<Issue[]>([])
const reportedIssues = ref<Issue[]>([])
const stats = ref<ProjectStat[]>([])
const projects = ref<{ id: string; name: string; key: string }[]>([])
const loadError = ref('')

const filterProject = ref<string | null>(null)
const filterStatus = ref<IssueStatus | null>(null)
const filterPriority = ref<IssuePriority | null>(null)
const filterDue = ref<'overdue' | 'today' | 'week' | 'undated' | null>(null)
const projectOptions = computed(() => projects.value.map(project => ({
  label: `${project.key} · ${project.name}`, name: project.name, value: project.id,
})))
const statusOptions = (['BACKLOG', 'TODO', 'IN_PROGRESS'] as const).map(value => ({ value, label: STATUS_LABEL[value] }))
const priorityOptions = (['HIGHEST', 'HIGH', 'MEDIUM', 'LOW', 'LOWEST'] as const).map(value => ({ value, label: PRIORITY_LABEL[value] }))
const dueOptions = [
  { value: 'overdue', label: '지연' },
  { value: 'today', label: '오늘' },
  { value: 'week', label: '7일 이내 (오늘 포함)' },
  { value: 'undated', label: '미지정' },
]

const search = ref<string | null>('')
const filtersExpanded = ref(false)
const filterCount = computed(() => [filterProject.value, filterStatus.value, filterPriority.value, filterDue.value].filter(Boolean).length)
const hasFilters = computed(() => !!search.value?.trim() || filterCount.value > 0)
const filteredStats = computed(() => stats.value.filter(stat => !filterProject.value || stat.projectId === filterProject.value))
function resetFilters() {
  search.value = ''
  filterProject.value = null
  filterStatus.value = null
  filterPriority.value = null
  filterDue.value = null
}
watch([filterProject, filterStatus, filterPriority, filterDue], () => { void load() })
const route = useRoute()
const activeGroup = ref<'all' | 'assigned' | 'reported'>(route.query.group === 'assigned' ? 'assigned' : 'all')
watch(() => route.query.group, group => {
  if (group === 'assigned' || group === 'reported' || group === 'all') activeGroup.value = group
})
const assignedOpen = ref(true)
const reportedOpen = ref(true)
const statsOpen = ref(true)

const detailIssue = ref<Issue | null>(null)
const detailOpen = ref(false)

const showAssigned = computed(() => activeGroup.value === 'all' || activeGroup.value === 'assigned')
const showReported = computed(() => activeGroup.value === 'all' || activeGroup.value === 'reported')

watch(activeGroup, (val) => {
  if (val === 'assigned') assignedOpen.value = true
  if (val === 'reported') reportedOpen.value = true
})

function matchSearch(issue: Issue): boolean {
  const q = search.value?.trim().toLowerCase()
  if (!q) return true
  return (
    issue.title.toLowerCase().includes(q) ||
    `${issue.projectKey ?? ''}-${issue.number}`.toLowerCase().includes(q)
  )
}

const filteredAssigned = computed(() => myIssues.value.filter(matchSearch))
const filteredReported = computed(() => reportedIssues.value.filter(matchSearch).sort(compareIssueDueDates))

const assignedRows = computed(() => buildAssignedIssueRows(filteredAssigned.value))
const visibleIssueCount = computed(() =>
  (showAssigned.value ? filteredAssigned.value.length : 0) + (showReported.value ? filteredReported.value.length : 0))

function dueDayDifference(d: string | null): number | null {
  if (!d) return null
  const diff = (Date.parse(fmtDateKst(d)) - Date.parse(fmtDateKst(new Date().toISOString()))) / 86400000
  return Number.isFinite(diff) ? diff : null
}

function fmtDue(d: string | null): string {
  const diff = dueDayDifference(d)
  if (diff === null) return '-'
  if (diff < 0) return `D+${Math.abs(diff)}`
  if (diff === 0) return 'D-Day'
  return `D-${diff}`
}

function dueDateClass(d: string | null): string {
  const diff = dueDayDifference(d)
  if (diff === null) return 'text-grey-5'
  if (diff < 0) return 'text-negative text-weight-medium'
  if (diff === 0) return 'text-warning text-weight-medium'
  return 'text-grey-6'
}

let loadSequence = 0
onBeforeUnmount(() => { loadSequence++ })
async function load() {
  const sequence = ++loadSequence
  loading.value = true
  loadError.value = ''
  try {
    const { data } = await api.get<{
      myIssues: Issue[]
      reportedIssues: Issue[]
      projectStats: ProjectStat[]
      filterProjects: { id: string; name: string; key: string }[]
    }>('/pm/dashboard', {
      params: {
        project_id: filterProject.value ?? undefined,
        status: filterStatus.value ?? undefined,
        priority: filterPriority.value ?? undefined,
        due: filterDue.value ?? undefined,
      },
    })
    if (sequence !== loadSequence) return
    myIssues.value = data.myIssues
    reportedIssues.value = data.reportedIssues
    stats.value = data.projectStats
    projects.value = data.filterProjects
  } catch (e) {
    if (sequence === loadSequence) loadError.value = getErrorMessage(e, '이슈를 불러오지 못했습니다. 다시 시도해 주세요.')
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

function openDetail(issue: Issue) {
  detailIssue.value = issue
  detailOpen.value = true
}

onMounted(load)
</script>

<style scoped>
.pm-dashboard-page { container-type: inline-size; }
.dashboard-title {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 12px;
  margin-right: auto;
}
.filter-summary {
  font-size: 13px;
  color: var(--bo-muted);
  font-variant-numeric: tabular-nums;
}
.filter-summary strong { color: var(--bo-secondary); font-weight: 600; }
.issue-groups {
  display: flex;
  padding: 3px;
  gap: 4px;
  border-radius: var(--bo-radius);
  border: 1px solid var(--bo-border);
  background: var(--bo-surface);
}
.issue-groups .q-btn {
  min-width: 68px;
  min-height: 32px;
  padding-inline: 12px;
  color: var(--bo-muted);
}
.issue-groups .q-btn[aria-pressed="true"] {
  background: var(--bo-accent-soft);
  color: var(--bo-accent-ink);
  font-weight: 700;
}

.bo-filterbar.dashboard-filters {
  display: grid;
  grid-template-columns: minmax(204px, 1.9fr) minmax(168px, 1.5fr) repeat(2, minmax(120px, 1fr)) minmax(140px, 1.15fr) auto;
}
.dashboard-filters .filter-toggle { display: none; }
.filter-options { display: contents; }
.dashboard-filters :deep(.q-field__append) { padding-left: 4px; }
.dashboard-filters .filter-reset {
  min-height: 40px;
  color: var(--bo-accent-ink);
}
.filter-reset:disabled { color: var(--bo-muted); }

/* 사이드바를 열고 닫아도 검색·프로젝트와 나머지 조건을 묶어서 배치한다. */
@container (max-width: 939px) {
  .bo-filterbar.dashboard-filters {
    grid-template-columns: repeat(2, minmax(0, 1fr)) minmax(0, 1.2fr) auto;
  }
  .dashboard-filters .bo-search { grid-column: span 2; }
  .project-filter { grid-column: 3 / -1; }
}
@container (max-width: 579px) {
  .dashboard-title { width: 100%; justify-content: space-between; }
  .issue-groups { width: 100%; }
  .issue-groups .q-btn { flex: 1; min-height: 40px; }
  .bo-filterbar.dashboard-filters {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 8px;
    padding: 12px;
  }
  .dashboard-filters .bo-search { grid-column: auto; }
  .dashboard-filters .filter-toggle {
    display: inline-flex;
    min-width: 76px;
    min-height: 40px;
    color: var(--bo-secondary);
  }
  .filter-toggle:is(.has-filters, [aria-expanded="true"]) {
    background: var(--bo-accent-soft);
    color: var(--bo-accent-ink);
  }
  .filter-options { display: none; }
  .filter-options.expanded {
    display: grid;
    grid-column: 1 / -1;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
  .project-filter { grid-column: 1 / -1; }
}
.issue-sections {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}
.issue-table {
  max-width: 100%;
  overflow-x: auto;
}
.issue-table-header,
.issue-table-row,
.hierarchy-context-row {
  min-width: 760px;
  flex-wrap: nowrap;
}

.section-toggle:hover {
  background: rgba(0, 0, 0, 0.03);
}

.issue-table-header {
  background: var(--bo-surface-subtle);
}

.issue-table-row {
  border-top: 1px solid rgba(0, 0, 0, 0.07);
}
.issue-table-row:hover {
  background: rgba(0, 0, 0, 0.025);
}

.hierarchy-context-row {
  min-height: 34px;
  background: #f8fafc;
  border-top: 1px solid rgba(0, 0, 0, 0.07);
}

.hierarchy-level-1 {
  background: #fbfcfd;
  border-left: 3px solid #cfd8dc;
}

.hierarchy-level-2 {
  background: #f8fafb;
  border-left: 6px solid #cfd8dc;
}

.hierarchy-level-2 .ic-icon {
  padding-left: 6px;
}

.hierarchy-level-1:hover,
.hierarchy-level-2:hover {
  background: #f5f8fa;
}

/* 고정폭 컬럼 */
.ic-icon     { width: 52px;  flex-shrink: 0; display: flex; align-items: center; gap: 2px; }
.subtask-row .ic-icon { width: 57px; }
.ic-key      { width: 96px;  flex-shrink: 0; padding-right: 8px; }
.ic-title    { flex: 1;      min-width: 0;   padding-right: 12px; }
.ic-priority { width: 72px;  flex-shrink: 0; }
.ic-status   { width: 84px;  flex-shrink: 0; }
.ic-assignee { width: 96px;  flex-shrink: 0; }
.ic-due      { width: 60px;  flex-shrink: 0; }

.ellipsis-text {
  display: block;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ic-title .row .ellipsis-text {
  flex: 1;
  min-width: 0;
}
</style>
