<template>
  <q-page padding class="sr-manage-page bo-page">

    <!-- ── 헤더 ───────────────────────────────────────────────────────── -->
    <div class="row items-center q-mb-lg sr-page-heading bo-page-heading">
      <div class="col">
        <h1 class="text-h5 text-weight-bold q-my-none bo-page-title">SR 관리</h1>
        <div class="text-caption text-grey-6 bo-page-description">접수된 SR을 검토 · 배정 · 처리합니다.</div>
      </div>
      <HelpButton feature="sr-manage" guide-path="/pm/sr/guide" />
      <q-btn v-if="isAdminUser" outline color="indigo-7" icon="settings" label="SR 기본 프로젝트"
        @click="srProjectDialog = true" />
      <q-btn outline icon="download" label="엑셀 다운로드" @click="downloadExcel" :loading="exporting" :disable="loading">
        <q-tooltip>현재 검색·필터 조건에 맞는 모든 SR을 내려받습니다.</q-tooltip>
      </q-btn>
    </div>

    <!-- ── 통계 카드 ─────────────────────────────────────────────────── -->
    <div v-if="stats" class="sr-stats q-mb-md" aria-label="SR 처리 현황">
        <component :is="c.tab ? 'button' : 'div'" v-for="c in statCards" :key="c.label"
          :type="c.tab ? 'button' : undefined" class="sr-stat"
          :class="{ 'sr-stat--clickable': c.tab }"
          :aria-pressed="c.tab ? statSelected(c.tab) : undefined"
          @click="c.tab && switchStatTab(c.tab)">
          <span class="sr-stat-label">{{ c.label }}</span>
          <strong class="sr-stat-value" :class="{ attention: c.attention }">{{ c.value }}</strong>
          <q-tooltip v-if="c.tab">{{ c.label }} 탭으로 이동</q-tooltip>
        </component>
    </div>

    <!-- ── 검색 / 필터 바 ────────────────────────────────────────────── -->
    <q-card flat bordered class="q-mb-md">
      <q-card-section class="sr-filter-section">
        <SrFilterBar
          :filter="srSearch.filter.value"
          :search="srSearch.search.value"
          :tab="srSearch.activeTab.value"
          :loading="loading"
          :pm-users="pmUsers"
          :filter-options="filterOptions"
          :options-loading="optionsLoading"
          :presets="srSearch.presets.value"
          :active-chips="resolvedChips"
          @apply="onFilterApply"
          @reset="onFilterReset"
          @chip-remove="onChipRemove"
          @save-preset="onSavePreset"
          @load-preset="onLoadPreset"
          @remove-preset="onRemovePreset"
        />
      </q-card-section>
    </q-card>

    <!-- ── 결과 요약 + 정렬 컨트롤 ──────────────────────────────────── -->
    <div class="row items-center justify-between q-mb-xs">
      <div class="text-caption text-grey-6">
        총 <strong class="text-dark">{{ pagination.rowsNumber.toLocaleString() }}</strong>건
        <span v-if="srSearch.activeFilterCount.value || srSearch.activeTab.value.length" class="q-ml-xs">
          · 필터 <strong class="text-indigo-7">{{ totalActiveConditions }}</strong>개 적용
        </span>
      </div>
      <div class="row items-center q-gutter-xs">
        <!-- 정렬 드롭다운 -->
        <q-btn-dropdown
          flat dense size="sm" no-icon-animation
          color="grey-7"
          :label="currentSortLabel" :aria-label="'정렬 기준 ' + currentSortLabel"
          icon="sort"
        >
          <q-list dense>
            <q-item
              v-for="opt in SORT_OPTIONS" :key="opt.label"
              clickable v-close-popup
              :active="pagination.sortBy === opt.sortBy && pagination.descending === opt.descending"
              active-class="bg-blue-1"
              @click="applySort(opt)"
            >
              <q-item-section>{{ opt.label }}</q-item-section>
            </q-item>
            <template v-if="$q.screen.width <= 760">
              <q-separator />
              <q-item-label header>열별 정렬</q-item-label>
              <q-item v-for="col in sortableColumns" :key="col.name" clickable v-close-popup
                :active="col.name === pagination.sortBy"
                @click="applySort({ sortBy: col.name, descending: col.name === pagination.sortBy && !pagination.descending })">
                <q-item-section>{{ col.label }}</q-item-section>
                <q-item-section v-if="col.name === pagination.sortBy" side>
                  <q-icon :name="pagination.descending ? 'arrow_downward' : 'arrow_upward'" size="16px" />
                </q-item-section>
              </q-item>
            </template>
          </q-list>
        </q-btn-dropdown>
      </div>
    </div>

    <!-- ── 테이블 ─────────────────────────────────────────────────────── -->
    <q-card flat bordered>
      <q-table
        class="sr-table" rows-per-page-label="페이지당 SR"
        :rows="rows"
        :columns="columns"
        row-key="id"
        :loading="loading"
        flat
        :class="{ 'no-top-bar': !selected.length }"
        :rows-per-page-options="[10, 20, 50, 100]"
        v-model:pagination="pagination"
        @request="onTableRequest"
        no-data-label="조회된 SR이 없습니다."
      >
        <!-- 선택 시 일괄 액션 바 -->
        <template #top>
          <div v-if="selected.length" class="row items-center full-width q-py-xs q-px-sm bulk-bar">
            <span class="text-caption text-grey-7 q-mr-sm">{{ selected.length }}개 선택됨</span>
            <q-btn-dropdown
              color="blue-7" label="상태 일괄 변경" size="sm" unelevated
              :loading="bulkChanging" no-icon-animation>
              <q-list dense>
                <q-item v-for="opt in STATUS_OPTIONS" :key="opt.value"
                  clickable v-close-popup @click="bulkStatusChange(opt.value)">
                  <q-item-section>
                    <q-badge :color="statusColor(opt.value)" :label="opt.label" text-color="white" class="sr-status-tone" :class="`sr-status-tone--${opt.value.toLowerCase()}`" />
                  </q-item-section>
                </q-item>
              </q-list>
            </q-btn-dropdown>
            <q-btn flat dense size="sm" color="grey-6" icon="close" class="q-ml-xs"
              @click="selected = []">
              <q-tooltip>선택 해제</q-tooltip>
            </q-btn>
          </div>
        </template>

        <template #body="{ row }">
          <q-tr class="sr-row cursor-pointer" @click="navigateToDetail(row)">
            <q-td class="sr-select" @click.stop>
              <q-checkbox :aria-label="row.srNo + ' 선택'" :model-value="isSelected(row)" @update:model-value="toggleSelect(row)" dense />
            </q-td>
            <q-td class="sr-number">
              <span class="sr-id">{{ row.srNo }}</span>
            </q-td>
            <q-td class="sr-title-cell">
              <div class="row items-center no-wrap sr-title-content">
                <div class="sr-title-copy">
                  <span class="sr-title-text ellipsis">{{ row.title }}</span>
                  <span class="sr-title-meta ellipsis">{{ [requestTypeLabel(row.requestType), row.relatedSystem].filter(Boolean).join(' · ') }}</span>
                  <q-tooltip>{{ formatTitle(row) }}</q-tooltip>
                </div>
                <span v-if="row.commentCount > 0" class="text-primary text-weight-medium" style="font-size:0.85rem">
                  ({{ row.commentCount }})
                </span>
                <q-badge v-if="row.isUrgent"  color="red-6" label="긴급" />
                <q-badge v-if="row.isDelayed" color="red-6" label="지연" />
              </div>
            </q-td>
            <q-td class="sr-department"><span class="sr-field-label">부서</span>{{ row.requesterDepartment }}</q-td>
            <q-td class="sr-requester" :class="isAdminUser ? 'editable-cell' : ''" @click.stop="isAdminUser && openRequesterPopup(row)">
              <span class="sr-field-label">요청자</span>
              <div class="row items-center no-wrap">
                <span>{{ row.requesterName }}</span>
                <q-icon v-if="isAdminUser" name="edit" size="11px" color="grey-4" class="edit-hint q-ml-xs" />
              </div>
              <q-popup-proxy v-if="isAdminUser" cover transition-show="scale" transition-hide="scale">
                <q-card flat class="q-pa-sm" style="min-width:260px">
                  <div class="text-caption text-grey-6 q-mb-sm">요청자 변경</div>
                  <q-select
                    v-model="requesterInput"
                    :options="filteredRequesterUsers"
                    option-value="id" :option-label="userDisplayName"
                    emit-value map-options
                    label="요청자 선택"
                    dense outlined
                    use-input hide-selected fill-input
                    input-debounce="0"
                    @filter="filterRequesterUsers"
                  >
                    <template #option="scope">
                      <q-item v-bind="scope.itemProps">
                        <q-item-section>
                          <q-item-label>{{ userDisplayName(scope.opt) }}</q-item-label>
                          <q-item-label caption>{{ scope.opt.team || '부서 미지정' }} · {{ scope.opt.email }}</q-item-label>
                        </q-item-section>
                      </q-item>
                    </template>
                    <template #no-option>
                      <q-item><q-item-section class="text-grey">없음</q-item-section></q-item>
                    </template>
                  </q-select>
                  <div class="row justify-end q-mt-sm q-gutter-xs">
                    <q-btn flat dense size="sm" label="취소" v-close-popup />
                    <q-btn unelevated dense size="sm" color="primary" label="저장"
                      v-close-popup :disable="!requesterInput || requesterInput === row.requesterId"
                      @click="saveRequester(row)" />
                  </div>
                </q-card>
              </q-popup-proxy>
            </q-td>
            <q-td class="sr-priority text-center editable-cell" @click.stop>
              <span class="sr-field-label">중요도</span>
              <div class="row items-center justify-center no-wrap">
                <q-badge :color="priorityColor(row.priority)" :label="priorityLabel(row.priority)" outline />
                <q-icon name="edit" size="11px" color="grey-4" class="edit-hint q-ml-xs" />
              </div>
              <q-popup-proxy cover transition-show="scale" transition-hide="scale">
                <q-card flat>
                  <q-list dense padding style="min-width:130px">
                    <q-item-label header class="text-caption text-grey-6 q-pb-xs">중요도 변경</q-item-label>
                    <q-item v-for="opt in priorityOptions" :key="opt.value"
                      clickable v-close-popup @click="inlinePatch(row, { priority: opt.value })"
                      :active="row.priority === opt.value" active-class="bg-blue-1">
                      <q-item-section>
                        <q-badge :color="priorityColor(opt.value)" :label="opt.label" outline />
                      </q-item-section>
                    </q-item>
                  </q-list>
                </q-card>
              </q-popup-proxy>
            </q-td>
            <!-- 인라인 상태 변경 -->
            <q-td class="sr-status text-center editable-cell" @click.stop>
              <div class="inline-block relative-position">
                <q-chip :color="statusColor(row.status)" text-color="white" dense size="12px"
                  :class="['sr-status-tone', `sr-status-tone--${row.status.toLowerCase()}`, { 'cursor-pointer': changingStatusId !== row.id }]">
                  <q-spinner v-if="changingStatusId === row.id" size="12px" class="q-mr-xs" />
                  {{ statusLabel(row.status) }}
                  <q-popup-proxy v-if="changingStatusId !== row.id" cover transition-show="scale" transition-hide="scale">
                    <q-card flat>
                      <q-list dense padding style="min-width:160px">
                        <q-item-label header class="text-caption text-grey-6 q-pb-xs">상태 변경</q-item-label>
                        <q-item v-for="opt in STATUS_OPTIONS" :key="opt.value"
                          clickable v-close-popup @click="requestStatusChange(row, opt.value)"
                          :active="row.status === opt.value" active-class="bg-blue-1">
                          <q-item-section>
                            <q-badge :color="statusColor(opt.value)" :label="opt.label" class="sr-status-tone" :class="`sr-status-tone--${opt.value.toLowerCase()}`"
                              text-color="white" style="font-size:0.72rem" />
                          </q-item-section>
                        </q-item>
                      </q-list>
                    </q-card>
                  </q-popup-proxy>
                </q-chip>
              </div>
            </q-td>
            <q-td class="sr-assignee editable-cell" @click.stop="openAssigneePopup(row)">
              <span class="sr-field-label">담당자</span>
              <div class="row items-center no-wrap">
                <span class="text-truncate" style="max-width:72px">{{ row.assigneeName || '-' }}</span>
                <q-icon name="edit" size="11px" color="grey-4" class="edit-hint q-ml-xs" />
              </div>
              <q-popup-proxy cover transition-show="scale" transition-hide="scale">
                <q-card flat class="q-pa-sm" style="min-width:220px">
                  <div class="text-caption text-grey-6 q-mb-sm">담당자 변경</div>
                  <q-select
                    v-model="assigneeInput"
                    :options="filteredPmUsers"
                    option-value="id" option-label="name"
                    emit-value map-options
                    label="담당자 선택"
                    dense outlined
                    use-input hide-selected fill-input
                    input-debounce="0"
                    @filter="filterUsers"
                  >
                    <template #no-option>
                      <q-item><q-item-section class="text-grey">없음</q-item-section></q-item>
                    </template>
                  </q-select>
                  <div class="row justify-end q-mt-sm q-gutter-xs">
                    <q-btn flat dense size="sm" label="취소" v-close-popup />
                    <q-btn unelevated dense size="sm" color="primary" label="저장"
                      v-close-popup :disable="!assigneeInput || !pmUsers.some(user => user.id === assigneeInput)"
                      @click="saveAssignee(row)" />
                  </div>
                </q-card>
              </q-popup-proxy>
            </q-td>
            <q-td class="sr-desired text-center editable-cell" @click.stop="openDatePopup(row)">
              <span class="sr-field-label">희망완료일</span>
              <div class="row items-center justify-center no-wrap">
                <span :class="row.isDelayed ? 'sr-late' : 'text-grey-7'">
                  {{ fmtDate(row.desiredDueDate) || '미지정' }}
                </span>
                <q-icon name="edit" size="11px" color="grey-4" class="edit-hint q-ml-xs" />
              </div>
              <q-popup-proxy cover transition-show="scale" transition-hide="scale">
                <q-card flat class="q-pa-sm" style="min-width:200px">
                  <div class="text-caption text-grey-6 q-mb-sm">희망완료일 변경</div>
                  <q-input v-model="dateInput" type="date" dense outlined />
                  <div class="row justify-end q-mt-sm q-gutter-xs">
                    <q-btn flat dense size="sm" label="취소" v-close-popup />
                    <q-btn unelevated dense size="sm" color="primary" label="저장"
                      v-close-popup @click="saveDueDate(row)" />
                  </div>
                </q-card>
              </q-popup-proxy>
            </q-td>
            <q-td class="sr-planned text-center editable-cell" @click.stop="openPlannedDatePopup(row)">
              <span class="sr-field-label">완료목표일</span>
              <div class="row items-center justify-center no-wrap">
                <span :class="row.isDelayed ? 'sr-late' : 'text-grey-7'">
                  {{ fmtDate(row.plannedDueDate) || '미지정' }}
                </span>
                <q-icon name="edit" size="11px" color="grey-4" class="edit-hint q-ml-xs" />
              </div>
              <q-popup-proxy cover transition-show="scale" transition-hide="scale">
                <q-card flat class="q-pa-sm" style="min-width:220px">
                  <div class="text-caption text-grey-6 q-mb-sm">완료목표일 변경 <span class="text-grey-4">(지연 판정 기준)</span></div>
                  <q-input v-model="plannedDateInput" type="date" dense outlined class="q-mb-sm" />
                  <q-input v-model="plannedDateReason" label="변경 사유 (선택)" dense outlined type="textarea" rows="2" />
                  <div class="row justify-end q-mt-sm q-gutter-xs">
                    <q-btn flat dense size="sm" label="취소" v-close-popup />
                    <q-btn unelevated dense size="sm" color="primary" label="저장"
                      v-close-popup @click="savePlannedDueDate(row)" />
                  </div>
                </q-card>
              </q-popup-proxy>
            </q-td>
            <q-td class="sr-created text-center text-grey-6"><span class="sr-field-label">접수일</span>{{ fmtDate(row.createdAt) }}</q-td>
            <q-td class="sr-open text-center" @click.stop>
              <q-btn flat dense round icon="open_in_new" size="sm" color="grey-7" :aria-label="row.srNo + ' 상세 보기'"
                @click="navigateToDetail(row)" />
            </q-td>
          </q-tr>
        </template>

        <template #no-data>
          <div class="full-width column flex-center q-pa-xl text-grey-5">
            <q-icon name="search_off" size="4rem" class="q-mb-md" />
            <div class="text-subtitle1">검색 조건에 맞는 SR이 없습니다.</div>
            <div class="text-caption q-mt-xs">필터를 변경하거나 검색어를 다시 확인해 주세요.</div>
            <q-btn
              outline color="primary" size="sm" label="필터 초기화"
              class="q-mt-md"
              @click="onFilterReset"
            />
          </div>
        </template>
      </q-table>
    </q-card>

    <!-- ── 상태 변경 사유 다이얼로그 ────────────────────────────────── -->
    <q-dialog v-model="statusDialog.open" no-backdrop-dismiss no-route-dismiss @show="onStatusDialogShow">
      <q-card style="min-width:400px">
        <q-card-section class="q-pb-sm">
          <div class="text-h6">{{ statusDialog.title }}</div>
          <div class="text-caption text-grey-6">상태를 <strong>{{ statusLabel(statusDialog.newStatus) }}</strong>으로 변경합니다.</div>
        </q-card-section>
        <q-card-section>
          <q-input
            ref="statusInputRef"
            v-model="statusDialog.input"
            :label="statusDialog.inputLabel"
            outlined autogrow :rows="3"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="primary" label="변경" unelevated
            :disable="!statusDialog.input.trim()"
            @click="confirmStatusChange" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- ── SR 기본 프로젝트 설정 다이얼로그 ─────────────────────────── -->
    <q-dialog v-model="srProjectDialog">
      <q-card style="min-width:460px">
        <q-card-section class="bo-dialog-heading q-pb-sm">
          <div class="text-h6">SR 기본 프로젝트 설정</div>
          <div class="text-caption opacity-80">담당자 배정 시 이슈가 자동 등록될 프로젝트를 선택하세요.</div>
        </q-card-section>
        <q-card-section class="q-pt-md">
          <q-select
            v-model="selectedSrProject"
            label="기본 프로젝트 *"
            outlined
            :options="projectOptions"
            option-label="label"
            option-value="value"
            emit-value map-options
            :loading="projectsLoading"
          />
          <div v-if="currentSrDefault" class="text-caption text-indigo-7 q-mt-xs">
            현재 기본 프로젝트: <strong>{{ currentSrDefault }}</strong>
          </div>
        </q-card-section>
        <q-card-actions align="right" class="q-px-md q-pb-md">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="indigo-7" unelevated label="저장" :loading="savingProject" @click="saveSrDefaultProject" />
        </q-card-actions>
      </q-card>
    </q-dialog>

  </q-page>
</template>

<script setup lang="ts">
import { useSrIssueCompletion } from 'src/composables/useSrIssueCompletion'
import { ref, computed, onMounted, watch, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuasar } from 'quasar'
import type { QTableProps, QInput } from 'quasar'
import { api } from 'src/boot/axios'
import {
  listAllSRs, getSRStats, changeSRStatus, patchSRInline, changePlannedDueDate, changeSRRequester,
  SR_STATUS_LABEL, SR_STATUS_COLOR,
  REQUEST_TYPE_LABEL, SR_PRIORITY_LABEL, SR_PRIORITY_COLOR,
  SR_PRIORITY_OPTIONS,
  type SRListItem, type SRStats, type SRStatus, type SRStatusChange,
} from 'src/services/sr'
import { envCategoryService } from 'src/services/envCategory'
import { listPmUsers, type PmUser } from 'src/services/pm/users'
import { listProjects, setSrDefaultProject, type Project } from 'src/services/pm/project'
import { useAuthStore } from 'src/stores/auth'
import { fmtDateKst } from 'src/utils/time/kst'
import HelpButton from 'src/components/HelpButton.vue'
import SrFilterBar from './components/SrFilterBar.vue'
import {
  useSrSearch,
  buildSrApiParams,
  SR_SORT_OPTIONS,
  type SrFilterState,
  type SrFilterPreset,
  type SRFilterOptions,
} from './useSrSearch'

// ── 상수 ─────────────────────────────────────────────────────────────────

const STATUS_OPTIONS = [
  'SUBMITTED', 'REVIEWING', 'PENDING_INFO', 'APPROVED', 'ASSIGNED',
  'IN_PROGRESS', 'COMPLETED', 'CONFIRMING', 'CLOSED', 'ON_HOLD', 'REJECTED', 'CANCELLED',
].map(s => ({ value: s, label: (SR_STATUS_LABEL as Record<string, string>)[s] ?? s }))

const SORT_OPTIONS = SR_SORT_OPTIONS

const priorityOptions = SR_PRIORITY_OPTIONS

// ── 스토어 / 라우터 ───────────────────────────────────────────────────────

const $q        = useQuasar()
const confirmIssueCompletion = useSrIssueCompletion()
const route     = useRoute()
const router    = useRouter()
const authStore = useAuthStore()

const isAdminUser = computed(() => authStore.me?.isAdmin || false)

// ── 검색 컴포저블 ─────────────────────────────────────────────────────────

const srSearch = useSrSearch()

// 전체 활성 조건 수 (탭 포함)
const totalActiveConditions = computed(() => {
  let n = srSearch.activeFilterCount.value
  if (srSearch.activeTab.value.length) n++
  return n
})

// assigneeId 칩을 사람 이름으로 치환한 칩 목록
const resolvedChips = computed(() =>
  srSearch.activeChips.value.map(chip => {
    if (chip.key === 'assigneeId') {
      const names = chip.value.split(', ').map(id => pmUsers.value.find(u => u.id === id)?.name || id)
      return { ...chip, value: names.join(', ') }
    }
    return chip
  }),
)

// ── 페이지네이션 / 정렬 ───────────────────────────────────────────────────

const pagination = ref({
  page:        1,
  rowsPerPage: 20,
  sortBy:      'created_at',
  descending:  true,
  rowsNumber:  0,
})

const currentSortLabel = computed(() => {
  const opt = SORT_OPTIONS.find(o =>
    o.sortBy === pagination.value.sortBy && o.descending === pagination.value.descending,
  )
  if (opt) return opt.label
  const column = sortableColumns.find(col => col.name === pagination.value.sortBy)
  return column ? column.label + (pagination.value.descending ? ' 내림차순' : ' 오름차순') : '최신 접수순'
})

function applySort(opt: { sortBy: string; descending: boolean }) {
  pagination.value.sortBy     = opt.sortBy
  pagination.value.descending = opt.descending
  pagination.value.page       = 1
  void fetchList()
  syncToUrl()
}

// ── 데이터 상태 ───────────────────────────────────────────────────────────

const loading   = ref(false)
const exporting = ref(false)
const rows      = ref<SRListItem[]>([])
const stats     = ref<SRStats | null>(null)
const selected  = ref<SRListItem[]>([])
const pmUsers   = ref<PmUser[]>([])
const relatedSystems = ref<string[]>([])
const usersLoading = ref(false)
const systemsLoading = ref(false)
const optionsLoading = computed(() => usersLoading.value || systemsLoading.value)
const uniqueOptions = (values: string[]) => [...new Set(values.filter(value => value.trim()))]
  .sort((a, b) => a.localeCompare(b, 'ko'))
const filterOptions = computed<SRFilterOptions>(() => ({
  requesterNames: uniqueOptions(pmUsers.value.map(user => user.name || user.email)),
  requesterDepartments: uniqueOptions(pmUsers.value.map(user => user.team || '')),
  relatedSystems: uniqueOptions(relatedSystems.value),
}))

// ── SR 기본 프로젝트 ──────────────────────────────────────────────────────

const srProjectDialog   = ref(false)
const projectsLoading   = ref(false)
const savingProject     = ref(false)
const allProjects       = ref<Project[]>([])
const selectedSrProject = ref<string | null>(null)

const projectOptions = computed(() =>
  allProjects.value.map(p => ({ label: `[${p.key}] ${p.name}`, value: p.id })),
)
const currentSrDefault = computed(() => {
  const p = allProjects.value.find(p => p.isSrDefault)
  return p ? `[${p.key}] ${p.name}` : null
})

// ── 인라인 편집 상태 ──────────────────────────────────────────────────────

const changingStatusId  = ref<string | null>(null)
const bulkChanging      = ref(false)
const filteredPmUsers   = ref<PmUser[]>([])
const archivedAssignee  = ref<PmUser | null>(null)
const filteredRequesterUsers = ref<PmUser[]>([])
const dateInput         = ref('')
const assigneeInput     = ref<string | null>(null)
const requesterInput    = ref<string | null>(null)
const plannedDateInput  = ref('')
const plannedDateReason = ref('')

const STATUS_NEEDS_REASON = new Set(['REJECTED', 'ON_HOLD', 'CANCELLED'])
const STATUS_NEEDS_RESULT = new Set(['COMPLETED'])

const statusDialog = ref({
  open:       false,
  row:        null as SRListItem | null,
  newStatus:  '' as SRStatus,
  title:      '',
  inputLabel: '',
  input:      '',
  fieldKey:   '' as 'reason' | 'process_result',
})
const statusInputRef = ref<QInput | null>(null)

// autofocus 대신 다이얼로그 진입 트랜지션이 끝난 뒤 한 번만 포커스한다
// (동시에 걸리면 한글 IME 조합이 깨지는 문제 방지).
function onStatusDialogShow() {
  void nextTick(() => statusInputRef.value?.focus())
}

// ── 테이블 컬럼 ───────────────────────────────────────────────────────────

const columns: NonNullable<QTableProps['columns']> = [
  { name: 'select',               label: '',           field: 'id',                   align: 'center', style: 'width:40px'  },
  { name: 'sr_no',                label: 'SR 번호',    field: 'sr_no',                align: 'left',   sortable: true, style: 'width:120px' },
  { name: 'title',                label: '요청 제목',  field: 'title',                align: 'left',   sortable: true  },
  { name: 'requester_department', label: '부서',       field: 'requester_department', align: 'left',   sortable: true, style: 'width:90px'  },
  { name: 'requester_name',       label: '요청자',     field: 'requester_name',       align: 'left',   sortable: true, style: 'width:80px'  },
  { name: 'priority',             label: '중요도',     field: 'priority',             align: 'center', sortable: true, style: 'width:70px'  },
  { name: 'status',               label: '상태',       field: 'status',               align: 'center', sortable: true, style: 'width:130px' },
  { name: 'assignee_name',        label: '담당자',     field: 'assignee_name',        align: 'left',   sortable: true, style: 'width:80px'  },
  { name: 'desired_due_date',     label: '희망완료일', field: 'desired_due_date',     align: 'center', sortable: true, style: 'width:95px'  },
  { name: 'planned_due_date',     label: '완료목표일', field: 'planned_due_date',     align: 'center', sortable: true, style: 'width:95px'  },
  { name: 'created_at',           label: '접수일',     field: 'created_at',           align: 'center', sortable: true, style: 'width:90px'  },
  { name: 'actions',              label: '',           field: 'id',                   align: 'center', style: 'width:50px'  },
]

const sortableColumns = columns.filter(col => col.sortable)

// ── 통계 카드 ─────────────────────────────────────────────────────────────

const statCards = computed(() => {
  if (!stats.value) return []
  return [
    { label: '전체',         value: stats.value.total,                    tab: [] },
    { label: '진행 중',      value: stats.value.inProgress,               tab: ['IN_PROGRESS', 'COMPLETED', 'CONFIRMING'] },
    { label: '완료',         value: stats.value.completed,                tab: ['CLOSED'] },
    { label: '지연',         value: stats.value.delayed, attention: stats.value.delayed > 0, tab: null },
    { label: '보류',         value: stats.value.onHold,                   tab: ['ON_HOLD'] },
    { label: '반려',         value: stats.value.rejected,                 tab: ['REJECTED'] },
    { label: '긴급',         value: stats.value.urgentCount, attention: stats.value.urgentCount > 0, tab: null },
    { label: '평균처리(일)', value: stats.value.avgProcessingDays ?? '-', tab: null          },
  ]
})

function statSelected(tab: string[]) {
  const active = srSearch.activeTab.value
  return active.length === tab.length && tab.every(status => active.includes(status))
}

// ── 헬퍼 ─────────────────────────────────────────────────────────────────

function isSelected(row: SRListItem) { return selected.value.some(r => r.id === row.id) }
function toggleSelect(row: SRListItem) {
  const idx = selected.value.findIndex(r => r.id === row.id)
  if (idx >= 0) selected.value.splice(idx, 1)
  else selected.value.push(row)
}

function statusLabel(s: string)      { return (SR_STATUS_LABEL   as Record<string, string>)[s] ?? s }
function statusColor(s: string)      { return (SR_STATUS_COLOR   as Record<string, string>)[s] ?? 'grey' }
function priorityLabel(s: string)    { return (SR_PRIORITY_LABEL as Record<string, string>)[s] ?? s }
function priorityColor(s: string)    { return (SR_PRIORITY_COLOR as Record<string, string>)[s] ?? 'grey' }
function requestTypeLabel(s: string) { return (REQUEST_TYPE_LABEL as Record<string, string>)[s] ?? s }
function fmtDate(d: string | null)   { return fmtDateKst(d) }
function formatTitle(row: SRListItem) {
  const type = requestTypeLabel(row.requestType)
  const sys  = row.relatedSystem ? `(${row.relatedSystem})` : ''
  return `[${type}]${sys} ${row.title}`
}

// ── 탭 전환 (통계 카드 클릭) ──────────────────────────────────────────────

function switchStatTab(tab: string[]) {
  srSearch.activeTab.value = [...tab]
  pagination.value.page = 1
  void fetchList()
  syncToUrl()
}

// ── 상세 페이지 이동 ──────────────────────────────────────────────────────

function navigateToDetail(row: SRListItem) {
  sessionStorage.setItem('sr-list-ids', JSON.stringify(rows.value.map(r => r.id)))
  void router.push(`/pm/sr/${row.id}`)
}

// ── API 조회 ──────────────────────────────────────────────────────────────

// 목록과 다운로드는 같은 검색·필터·정렬을 사용하고 목록에만 페이지 범위를 추가한다.
const listQueryParams = computed(() => {
  const search = srSearch.search.value.trim()
  return buildSrApiParams(srSearch.filter.value, srSearch.activeTab.value, {
    sort_by: pagination.value.sortBy || 'created_at',
    descending: pagination.value.descending,
    ...(search ? { search } : {}),
  })
})

// Status cards describe the filtered scope before applying a status selection.
const statsQueryParams = computed(() => {
  const search = srSearch.search.value.trim()
  return buildSrApiParams(srSearch.filter.value, [], search ? { search } : {})
})

async function fetchUsers() {
  usersLoading.value = true
  try {
    const users = await listPmUsers()
    pmUsers.value = users
    filteredPmUsers.value = users
    filteredRequesterUsers.value = users
  } catch {
    $q.notify({
      type: 'negative', message: '회원 목록을 불러오지 못했습니다.',
      actions: [{ label: '재시도', color: 'white', handler: () => { void fetchUsers() } }],
    })
  } finally {
    usersLoading.value = false
  }
}

async function fetchSystems() {
  systemsLoading.value = true
  try {
    relatedSystems.value = (await envCategoryService.itemsByKey('target_system')).map(item => item.label)
  } catch {
    $q.notify({
      type: 'negative', message: '대상 시스템 목록을 불러오지 못했습니다.',
      actions: [{ label: '재시도', color: 'white', handler: () => { void fetchSystems() } }],
    })
  } finally {
    systemsLoading.value = false
  }
}

let latestListRequest = 0
async function fetchList() {
  const requestId = ++latestListRequest
  loading.value = true
  try {
    const skip = (pagination.value.page - 1) * pagination.value.rowsPerPage
    const params = {
      ...listQueryParams.value,
      skip,
      limit: pagination.value.rowsPerPage,
    }
    const [page, srStats] = await Promise.all([listAllSRs(params), getSRStats(statsQueryParams.value)])
    if (requestId !== latestListRequest) return
    rows.value  = page.items
    stats.value = srStats
    pagination.value.rowsNumber = page.total
  } catch (e) {
    if (requestId !== latestListRequest) return
    const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    $q.notify({ type: 'negative', message: msg || 'SR 목록을 불러오는데 실패했습니다.' })
  } finally {
    if (requestId === latestListRequest) loading.value = false
  }
}

// ── 필터 바 이벤트 핸들러 ────────────────────────────────────────────────

function onFilterApply(newFilter: SrFilterState, newSearch: string, newTab: string[]) {
  srSearch.filter.value    = newFilter
  srSearch.search.value    = newSearch
  srSearch.activeTab.value = newTab
  pagination.value.page    = 1
  void fetchList()
  syncToUrl()
}

function onFilterReset() {
  srSearch.reset()
  pagination.value.page = 1
  void fetchList()
  syncToUrl()
}

function onChipRemove(key: string) {
  srSearch.clearChip(key)
  pagination.value.page = 1
  void fetchList()
  syncToUrl()
}

function onSavePreset() {
  $q.dialog({
    title: '프리셋 저장',
    prompt: { model: '', label: '프리셋 이름', type: 'text' },
    cancel: true,
  }).onOk((name: string) => {
    if (!name.trim()) return
    srSearch.savePreset(name.trim())
    $q.notify({ type: 'positive', message: '프리셋이 저장되었습니다.' })
  })
}

function onLoadPreset(p: SrFilterPreset) {
  srSearch.loadPreset(p)
  pagination.value.page = 1
  void fetchList()
  syncToUrl()
}

function onRemovePreset(i: number) {
  srSearch.removePreset(i)
}

// ── 페이지네이션 핸들러 ───────────────────────────────────────────────────

function onTableRequest(props: {
  pagination: { page: number; rowsPerPage: number; sortBy: string; descending: boolean }
}) {
  pagination.value.page        = props.pagination.page
  pagination.value.rowsPerPage = props.pagination.rowsPerPage
  pagination.value.sortBy      = props.pagination.sortBy
  pagination.value.descending  = props.pagination.descending
  void fetchList()
  syncToUrl()
}

// ── URL 동기화 ────────────────────────────────────────────────────────────

function syncToUrl() {
  const q = srSearch.toUrlQuery(
    pagination.value.page,
    pagination.value.rowsPerPage,
    pagination.value.sortBy,
    pagination.value.descending,
  )
  void router.replace({ query: q })
}

function initFromUrl() {
  srSearch.readUrl(route.query as Record<string, string | (string | null)[]>)
  const q = route.query
  if (q.page) pagination.value.page        = Number(q.page)
  if (q.rows) pagination.value.rowsPerPage = Number(q.rows)
  if (q.sort) pagination.value.sortBy      = String(q.sort)
  if (q.asc)  pagination.value.descending  = q.asc !== '1'
}

// ── 인라인 필드 편집 ─────────────────────────────────────────────────────

async function inlinePatch(
  row: SRListItem,
  patch: { priority?: string; desired_due_date?: string | null; assignee_id?: string | null; assignee_name?: string | null },
) {
  try {
    await patchSRInline(row.id, patch)
    if (patch.priority !== undefined)         row.priority       = patch.priority as SRListItem['priority']
    if (patch.desired_due_date !== undefined) row.desiredDueDate = patch.desired_due_date
    if (patch.assignee_id      !== undefined) row.assigneeId     = patch.assignee_id
    if (patch.assignee_name    !== undefined) row.assigneeName   = patch.assignee_name
    $q.notify({ type: 'positive', message: '변경되었습니다.', timeout: 1500 })
  } catch (e) {
    const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    $q.notify({ type: 'negative', message: msg || '변경에 실패했습니다.' })
  }
}

function openDatePopup(row: SRListItem) {
  dateInput.value = row.desiredDueDate ? row.desiredDueDate.substring(0, 10) : ''
}

function saveDueDate(row: SRListItem) {
  const iso = dateInput.value ? `${dateInput.value}T00:00:00Z` : null
  void inlinePatch(row, { desired_due_date: iso })
}

function openPlannedDatePopup(row: SRListItem) {
  plannedDateInput.value  = row.plannedDueDate ? row.plannedDueDate.substring(0, 10) : ''
  plannedDateReason.value = ''
}

async function savePlannedDueDate(row: SRListItem) {
  if (!plannedDateInput.value) return
  const iso = `${plannedDateInput.value}T00:00:00Z`
  try {
    await changePlannedDueDate(row.id, iso, plannedDateReason.value.trim() || undefined)
    row.plannedDueDate = iso
    $q.notify({ type: 'positive', message: '완료목표일이 변경되었습니다.', timeout: 1500 })
  } catch (e) {
    const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    $q.notify({ type: 'negative', message: msg || '변경에 실패했습니다.' })
  }
}

function openAssigneePopup(row: SRListItem) {
  assigneeInput.value   = row.assigneeId ?? null
  archivedAssignee.value = row.assigneeId && !pmUsers.value.some(user => user.id === row.assigneeId)
    ? { id: row.assigneeId, name: row.assigneeName || '삭제된 회원', email: '' }
    : null
  filteredPmUsers.value = archivedAssignee.value ? [archivedAssignee.value, ...pmUsers.value] : pmUsers.value
}

function filterUsers(val: string, update: (fn: () => void) => void) {
  update(() => {
    const q = val.toLowerCase()
    const options = archivedAssignee.value ? [archivedAssignee.value, ...pmUsers.value] : pmUsers.value
    filteredPmUsers.value = q
      ? options.filter(u =>
          (u.name || '').toLowerCase().includes(q) || (u.email || '').toLowerCase().includes(q),
        )
      : options
  })
}

function saveAssignee(row: SRListItem) {
  const user = pmUsers.value.find(u => u.id === assigneeInput.value)
  if (!user) return
  void inlinePatch(row, { assignee_id: user.id, assignee_name: user.name })
}

function userDisplayName(user: PmUser): string {
  return user.name || user.email
}

function openRequesterPopup(row: SRListItem) {
  requesterInput.value = row.requesterId
  filteredRequesterUsers.value = pmUsers.value
}

function filterRequesterUsers(val: string, update: (fn: () => void) => void) {
  update(() => {
    const q = val.trim().toLowerCase()
    filteredRequesterUsers.value = q
      ? pmUsers.value.filter(user =>
          userDisplayName(user).toLowerCase().includes(q)
          || user.email.toLowerCase().includes(q)
          || (user.team || '').toLowerCase().includes(q),
        )
      : pmUsers.value
  })
}

async function saveRequester(row: SRListItem) {
  if (!requesterInput.value || requesterInput.value === row.requesterId) return
  try {
    const updated = await changeSRRequester(row.id, requesterInput.value)
    row.requesterId = updated.requesterId
    row.requesterName = updated.requesterName
    row.requesterDepartment = updated.requesterDepartment
    $q.notify({ type: 'positive', message: '요청자가 변경되었습니다.', timeout: 1500 })
  } catch (e) {
    const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    $q.notify({ type: 'negative', message: msg || '요청자 변경에 실패했습니다.' })
  }
}

// ── 상태 변경 ────────────────────────────────────────────────────────────

function requestStatusChange(row: SRListItem, newStatus: string) {
  if (row.status === newStatus) return
  const ns = newStatus as SRStatus
  if (STATUS_NEEDS_REASON.has(newStatus)) {
    statusDialog.value = { open: true, row, newStatus: ns, title: '변경 사유 입력', inputLabel: '사유 *', input: '', fieldKey: 'reason' }
  } else if (STATUS_NEEDS_RESULT.has(newStatus)) {
    statusDialog.value = { open: true, row, newStatus: ns, title: '처리 결과 입력', inputLabel: '처리 결과 *', input: '', fieldKey: 'process_result' }
  } else {
    void doStatusChange(row, ns, {})
  }
}

function confirmStatusChange() {
  const { row, newStatus, input, fieldKey } = statusDialog.value
  if (!input.trim()) return
  statusDialog.value.open = false
  const extra: Partial<Pick<SRStatusChange, 'reason' | 'process_result'>> =
    fieldKey === 'reason' ? { reason: input.trim() } : { process_result: input.trim() }
  if (row) void doStatusChange(row, newStatus, extra)
  else     void doBulkStatusChange(newStatus, extra)
}

async function doStatusChange(
  row: SRListItem,
  newStatus: SRStatus,
  extra: Partial<Pick<SRStatusChange, 'reason' | 'process_result'>>,
) {
  changingStatusId.value = row.id
  try {
    const completeLinkedIssues = await confirmIssueCompletion([row.id], newStatus)
    await changeSRStatus(row.id, { status: newStatus, ...extra, complete_linked_issues: completeLinkedIssues })
    row.status = newStatus
    $q.notify({ type: 'positive', message: `"${statusLabel(newStatus)}"로 변경되었습니다.` })
  } catch (e) {
    const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    $q.notify({ type: 'negative', message: msg || '상태 변경에 실패했습니다.' })
  } finally {
    changingStatusId.value = null
  }
}

// ── 일괄 상태 변경 ────────────────────────────────────────────────────────

function bulkStatusChange(newStatus: string) {
  if (!selected.value.length) return
  const ns = newStatus as SRStatus
  if (STATUS_NEEDS_REASON.has(newStatus) || STATUS_NEEDS_RESULT.has(newStatus)) {
    statusDialog.value = {
      open: true, row: null, newStatus: ns,
      title: STATUS_NEEDS_RESULT.has(newStatus) ? '처리 결과 입력' : '변경 사유 입력',
      inputLabel: STATUS_NEEDS_RESULT.has(newStatus) ? '처리 결과 *' : '사유 *',
      input: '',
      fieldKey: STATUS_NEEDS_RESULT.has(newStatus) ? 'process_result' : 'reason',
    }
  } else {
    void doBulkStatusChange(ns, {})
  }
}

async function doBulkStatusChange(
  newStatus: SRStatus,
  extra: Partial<Pick<SRStatusChange, 'reason' | 'process_result'>>,
) {
  bulkChanging.value = true
  let successCount = 0
  const rows = [...selected.value]
  let completeLinkedIssues = false
  try {
    completeLinkedIssues = await confirmIssueCompletion(rows.map(row => row.id), newStatus)
  } catch {
    bulkChanging.value = false
    $q.notify({ type: 'negative', message: '연결된 일감을 확인하지 못했습니다. 다시 시도해 주세요.' })
    return
  }
  for (const row of rows) {
    try {
      await changeSRStatus(row.id, { status: newStatus, ...extra, complete_linked_issues: completeLinkedIssues })
      row.status = newStatus
      successCount++
    } catch { /* 개별 실패 무시 */ }
  }
  bulkChanging.value = false
  $q.notify({ type: 'positive', message: `${successCount}개가 "${statusLabel(newStatus)}"로 변경되었습니다.` })
  selected.value = []
}

// ── 엑셀 다운로드 ────────────────────────────────────────────────────────

async function downloadExcel() {
  exporting.value = true
  try {
    const params = listQueryParams.value
    const res = await api.get('/admin/schedule/service-requests/export', { params, responseType: 'blob' })
    const url = URL.createObjectURL(res.data as Blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'SR_목록.xlsx'
    a.click()
    URL.revokeObjectURL(url)
  } catch {
    $q.notify({ type: 'negative', message: 'Excel 다운로드에 실패했습니다.' })
  } finally {
    exporting.value = false
  }
}

// ── SR 기본 프로젝트 ──────────────────────────────────────────────────────

async function loadProjects() {
  projectsLoading.value = true
  try {
    allProjects.value = await listProjects()
    const current = allProjects.value.find(p => p.isSrDefault)
    selectedSrProject.value = current?.id ?? null
  } catch { /* 무시 */ } finally {
    projectsLoading.value = false
  }
}

async function saveSrDefaultProject() {
  if (!selectedSrProject.value) return
  savingProject.value = true
  try {
    await setSrDefaultProject(selectedSrProject.value)
    await loadProjects()
    $q.notify({ type: 'positive', message: 'SR 기본 프로젝트가 설정되었습니다.' })
    srProjectDialog.value = false
  } catch (e) {
    const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    $q.notify({ type: 'negative', message: msg || '설정 실패' })
  } finally {
    savingProject.value = false
  }
}

// ── 생명주기 ──────────────────────────────────────────────────────────────

onMounted(() => {
  initFromUrl()
  void fetchList()
  void fetchUsers()
  void fetchSystems()
})

watch(srProjectDialog, (open) => { if (open) void loadProjects() })
</script>

<style scoped>
.sr-page-heading { gap: 10px; }
.sr-page-heading > .col { min-width: 200px; }
.sr-page-heading .text-caption { margin-top: 6px; font-size: 13px; }
.sr-stats { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); border: 1px solid var(--bo-border); background: var(--bo-surface); border-radius: var(--bo-radius); }
.sr-stat { display: flex; flex-direction: column; gap: 4px; padding: 14px 16px; border: 0; border-radius: var(--bo-radius); color: var(--bo-text); background: transparent; text-align: left; font: inherit; min-width: 0; }
.sr-stat-label { font-size: 12px; color: var(--bo-muted); white-space: nowrap; }
.sr-stat-value { font-size: 23px; line-height: 1.2; font-weight: 650; font-variant-numeric: tabular-nums; }
.sr-stat--clickable { cursor: pointer; }
.sr-stat--clickable:hover { background: var(--bo-surface-subtle); }
.sr-stat[aria-pressed="true"] { background: var(--bo-accent-soft); color: var(--bo-accent-ink); }
.sr-stat[aria-pressed="true"] .sr-stat-label { color: inherit; font-weight: 650; }
.sr-stat-value.attention { color: var(--bo-danger); }
.sr-filter-section { padding: 14px 16px 6px; }
@media (max-width: 1200px) {
  .sr-stats { grid-template-columns: repeat(4, minmax(0, 1fr)); }
}
@media (max-width: 599px) {
  .sr-page-heading > .col { flex: 1 1 90px; min-width: 90px; }
  .sr-page-heading .bo-page-description { display: none; }
  .sr-stat { padding: 10px 6px; gap: 4px; }
  .sr-stat-value { font-size: 19px; }
  .sr-stat-label { font-size: 11px; }
  .sr-filter-section { padding: 12px 10px 4px; }
}

.bulk-bar {
  background: var(--bo-accent-soft);
  border-radius: 4px;
  min-height: 36px;
}

/* 선택된 행이 없을 땐 상단 빈 여백(q-table__top)을 접어서 표시하지 않음 */
:deep(.no-top-bar .q-table__top) {
  padding: 0;
  min-height: 0;
}

.sr-table :deep(.q-table :is(td, th)) { padding-inline: 7px; }
@media (min-width: 761px) { .sr-table :deep(.q-table tbody td) { height: 62px; } }
.sr-id { color: var(--bo-accent-ink); font-weight: 550; }
.sr-late { color: var(--bo-danger); font-weight: 600; }
.sr-status .sr-status-tone { min-height: 24px; border-radius: 6px; padding-inline: 8px; font-weight: 550; }
.sr-status .sr-status-tone:is(.sr-status-tone--submitted, .sr-status-tone--assigned, .sr-status-tone--in_progress) {
  background: var(--bo-accent-soft) !important;
  color: var(--bo-accent-ink) !important;
}
.sr-status .sr-status-tone:is(.sr-status-tone--closed, .sr-status-tone--completed) {
  background: color-mix(in srgb, var(--bo-success) 10%, var(--bo-surface)) !important;
  color: var(--bo-success) !important;
}
.sr-title-cell { width: clamp(200px, 20vw, 320px); max-width: clamp(200px, 20vw, 320px); }
.sr-title-content { max-width: 100%; gap: 6px; }
.sr-title-copy { display: grid; gap: 3px; min-width: 0; }
.sr-title-text { font-size: 14px; font-weight: 600; color: var(--bo-text); }
.sr-title-meta { font-size: 12px; color: var(--bo-muted); }
.sr-field-label { display: none; }

@media screen and (max-width: 760px) {
  .sr-table :deep(.q-table), .sr-table :deep(tbody) { display: block; }
  .sr-table :deep(thead) { display: none; }
  .sr-table .sr-row {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px 6px;
    padding: 12px;
    height: auto;
  }
  .sr-row + .sr-row { border-top: 1px solid var(--bo-border); }
  .sr-table .sr-row:hover { background: var(--bo-surface-subtle); }
  .sr-table .sr-row:hover > td::before { background: transparent; }
  .sr-table .sr-row td {
    display: flex; flex-direction: column; align-items: flex-start; justify-content: center;
    padding: 0; min-width: 0; height: auto; border: 0; font-size: 12px;
    white-space: normal; overflow-wrap: anywhere; text-align: left;
  }
  .sr-table .sr-row .sr-select { grid-area: 1 / 1; width: 28px; z-index: 1; }
  .sr-table .sr-row .sr-number { grid-area: 1 / 1 / 2 / 3; padding-left: 30px; }
  .sr-table .sr-row .sr-status { grid-area: 1 / 3; align-items: flex-end; }
  .sr-table .sr-row .sr-title-cell { grid-area: 2 / 1 / 3 / 4; width: 100%; max-width: none; }
  .sr-table .sr-row .sr-title-text { white-space: normal; }
  .sr-table .sr-row .sr-assignee { grid-area: 3 / 3; }
  .sr-table .sr-row .sr-priority { grid-area: 5 / 1; flex-direction: row; align-items: center; justify-content: flex-start; gap: 6px; }
  .sr-table .sr-row .sr-open { grid-area: 5 / 3; align-items: flex-end; }
  .sr-table .sr-row .edit-hint { display: none; }
  .sr-field-label { display: block; font-size: 11px; color: var(--bo-muted); }
}

.editable-cell {
  cursor: pointer;
  transition: background-color 0.12s;
}
.editable-cell:hover {
  background-color: rgba(25, 118, 210, 0.07) !important;
}
.editable-cell .edit-hint {
  opacity: 0;
  transition: opacity 0.12s;
  flex-shrink: 0;
}
.editable-cell:hover .edit-hint {
  opacity: 1;
}

:global(body.body--dark .sr-status-tone) {
  color: #edf3fb !important;
  border: 1px solid transparent;
}
:global(body.body--dark .sr-status-tone--draft),
:global(body.body--dark .sr-status-tone--cancelled) {
  background: #344155 !important;
  border-color: #7f91a9;
}
:global(body.body--dark .sr-status-tone--submitted),
:global(body.body--dark .sr-status-tone--assigned),
:global(body.body--dark .sr-status-tone--in_progress) {
  background: #234c75 !important;
  border-color: #6598c7;
}
:global(body.body--dark .sr-status-tone--reviewing),
:global(body.body--dark .sr-status-tone--pending_info) {
  background: #624720 !important;
  border-color: #c49a59;
}
:global(body.body--dark .sr-status-tone--rejected) {
  background: #632b35 !important;
  border-color: #bd6b7b;
}
:global(body.body--dark .sr-status-tone--approved) {
  background: #1c504c !important;
  border-color: #58a9a0;
}
:global(body.body--dark .sr-status-tone--completed),
:global(body.body--dark .sr-status-tone--closed) {
  background: #204c3a !important;
  border-color: #4b9b70;
}
:global(body.body--dark .sr-status-tone--confirming) {
  background: #4a3663 !important;
  border-color: #a282bf;
}
:global(body.body--dark .sr-status-tone--on_hold) {
  background: #4a3a31 !important;
  border-color: #a68b7b;
}
</style>
