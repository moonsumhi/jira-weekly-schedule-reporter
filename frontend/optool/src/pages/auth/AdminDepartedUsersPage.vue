<template>
  <q-page class="q-pa-md bo-page departed-page">
    <div class="row items-center q-gutter-sm q-mb-md bo-page-heading">
      <q-btn flat round icon="arrow_back" aria-label="회원 목록으로" @click="router.push('/admin/users')" />
      <div>
        <div role="heading" aria-level="1" class="text-h6 bo-page-title">퇴사자 업무 인계</div>
        <div class="text-caption text-grey-7">삭제된 회원의 업무와 자료를 후임에게 배정하거나 배정 없이 종결합니다.</div>
      </div>
      <q-space />
      <q-btn outline icon="refresh" label="새로고침" :loading="loading" @click="loadDepartures" />
    </div>

    <q-banner rounded class="bg-blue-1 text-blue-grey-10 q-mb-md">
      이 화면에는 기능 적용 후 삭제된 회원부터 기록됩니다. 배정 없이 종결하면 인계 대기만 종료되며 원본 업무의 담당자나 상태는 바뀌지 않습니다.
    </q-banner>

    <q-card bordered>
      <q-card-section class="row items-center q-col-gutter-md">
        <div class="col-12 col-md-5">
          <q-select
            v-model="selectedDepartureId"
            outlined dense emit-value map-options
            label="퇴사 회원"
            :options="departureOptions"
            :loading="loading"
            @update:model-value="loadDeparture"
          />
        </div>
        <div v-if="detail" class="col-12 col-md">
          <div class="text-subtitle1 text-weight-medium">{{ detail.former_user_name }}</div>
          <div class="text-caption text-grey-7">
            {{ detail.email }}<span v-if="detail.team"> · {{ detail.team }}</span>
            <span v-if="detail.employee_number"> · 사번 {{ detail.employee_number }}</span>
            <span> · 삭제 {{ formatDate(detail.deleted_at) }}</span>
          </div>
        </div>
      </q-card-section>

      <template v-if="detail">
        <q-separator />
        <q-card-section class="row q-col-gutter-sm summary-grid">
          <div class="col-6 col-md-3"><q-card flat bordered class="summary-card"><q-card-section><div class="text-caption">인계 대기</div><div class="text-h6">{{ detail.pending_count }}</div></q-card-section></q-card></div>
          <div class="col-6 col-md-3"><q-card flat bordered class="summary-card"><q-card-section><div class="text-caption">배정 완료</div><div class="text-h6">{{ detail.assigned_count }}</div></q-card-section></q-card></div>
          <div class="col-6 col-md-3"><q-card flat bordered class="summary-card"><q-card-section><div class="text-caption">배정 없이 종결</div><div class="text-h6">{{ detail.closed_count }}</div></q-card-section></q-card></div>
          <div class="col-6 col-md-3"><q-card flat bordered class="summary-card"><q-card-section><div class="text-caption">기존 이력</div><div class="text-h6">{{ detail.history_count }}</div></q-card-section></q-card></div>
        </q-card-section>

        <q-separator />
        <q-card-section v-if="detail.items.length" class="q-pa-none">
          <div v-for="item in detail.items" :key="item.id" class="responsibility-row q-pa-md">
            <div class="row items-start no-wrap q-col-gutter-md">
              <div class="col-auto"><q-icon :name="iconFor(item.kind)" size="22px" color="primary" /></div>
              <div class="col min-width-0">
                <div class="row items-center q-gutter-xs">
                  <span class="text-caption text-grey-7">{{ item.category }}</span>
                  <q-badge :color="stateColor(item.state)" :label="stateLabel(item.state)" />
                  <q-badge v-if="item.status" outline color="grey-7" :label="statusLabel(item.status)" />
                </div>
                <div class="text-body1 text-weight-medium q-mt-xs break-word">{{ item.title }}</div>
                <div v-if="item.detail" class="text-caption text-grey-7 q-mt-xs">{{ item.detail }}</div>
                <div v-if="item.state === 'ASSIGNED'" class="text-caption text-positive q-mt-xs">
                  현재 담당: {{ item.assigned_user_name }}<span v-if="item.assigned_user_email"> · {{ item.assigned_user_email }}</span>
                </div>
                <div v-if="item.state === 'HISTORY'" class="text-caption text-grey-6 q-mt-xs">
                  당시 담당자와 처리 이력을 보존했습니다.
                </div>
                <div v-if="item.state === 'CLOSED'" class="text-caption text-grey-7 q-mt-xs">
                  {{ item.closed_by_name }} · {{ formatDate(item.closed_at) }} · 사유: {{ item.close_reason }}
                </div>
              </div>
              <div v-if="item.state === 'PENDING' && item.transferable" class="col-12 col-sm-5 col-md-4 handover-controls">
                <q-select
                  v-model="selectedSuccessors[item.id]"
                  dense outlined emit-value map-options use-input input-debounce="150"
                  label="후임 담당자"
                  :options="successorOptions"
                  option-label="label" option-value="value"
                  :loading="usersLoading || assigningItem === item.id"
                  :disable="assigningItem === item.id"
                  @filter="filterSuccessors"
                />
                <q-btn
                  class="q-mt-xs full-width"
                  color="primary" icon="how_to_reg" label="이 업무 배정"
                  :loading="assigningItem === item.id"
                  :disable="!selectedSuccessors[item.id] || assigningItem === item.id"
                  @click="assignItem(item)"
                />
                <q-btn
                  class="q-mt-xs full-width"
                  outline color="grey-7" icon="task_alt" label="배정 없이 종결"
                  :disable="assigningItem === item.id || closingItem === item.id"
                  @click="openCloseDialog(item)"
                />
              </div>
            </div>
          </div>
        </q-card-section>
        <q-card-section v-else class="text-center text-grey-7 q-pa-xl">
          이 회원에게 기록된 메뉴 권한, 프로젝트, 업무 또는 소유 자료가 없습니다.
        </q-card-section>
      </template>
      <q-card-section v-else-if="!loading" class="text-center text-grey-7 q-pa-xl">
        {{ departures.length ? '퇴사 회원을 선택해 인계 현황을 확인하세요.' : '아직 기록된 퇴사 회원이 없습니다.' }}
      </q-card-section>
    </q-card>
    <q-dialog v-model="closeDialog">
      <q-card class="close-dialog">
        <q-card-section class="text-h6">배정 없이 종결</q-card-section>
        <q-card-section>
          <div class="q-mb-md">{{ closeTarget?.title }}</div>
          <div class="text-caption text-grey-7 q-mb-md">인계 대기만 종료합니다. 원본 업무의 담당자와 상태는 바뀌지 않습니다.</div>
          <q-input v-model="closeReason" outlined autofocus type="textarea" label="종결 사유" maxlength="500" counter />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup :disable="!!closingItem" />
          <q-btn color="primary" label="종결" :loading="!!closingItem" :disable="!closeReason.trim()" @click="closeItem" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useRouter } from 'vue-router'
import { api } from 'boot/axios'
import { getErrorMessage } from 'src/utils/http/error'

type DepartureSummary = {
  id: string
  former_user_id: string
  former_user_name: string
  email: string
  team?: string | null
  deleted_at: string
  item_count: number
  pending_count: number
  assigned_count: number
  closed_count: number
  history_count: number
}

type Responsibility = {
  id: string
  kind: string
  category: string
  title: string
  detail?: string
  status?: string | null
  project_name?: string | null
  state: 'PENDING' | 'PROCESSING' | 'ASSIGNED' | 'CLOSED' | 'HISTORY'
  transferable: boolean
  assigned_user_id?: string | null
  assigned_user_name?: string | null
  assigned_user_email?: string | null
  close_reason?: string | null
  closed_at?: string | null
  closed_by_name?: string | null
}

type DepartureDetail = DepartureSummary & {
  employee_number?: string | null
  position?: string | null
  deleted_by_name?: string
  items: Responsibility[]
}

type ActiveUser = {
  id: string
  email: string
  full_name?: string | null
  fullName?: string | null
  is_blocked?: boolean
  isBlocked?: boolean
}

type UserOption = { label: string; value: string }

const $q = useQuasar()
const router = useRouter()
const loading = ref(false)
const usersLoading = ref(false)
const departures = ref<DepartureSummary[]>([])
const detail = ref<DepartureDetail | null>(null)
const activeUsers = ref<ActiveUser[]>([])
const selectedDepartureId = ref<string | null>(null)
const selectedSuccessors = reactive<Record<string, string | null>>({})
const assigningItem = ref<string | null>(null)
const closingItem = ref<string | null>(null)
const closeDialog = ref(false)
const closeTarget = ref<Responsibility | null>(null)
const closeReason = ref('')
const successorFilter = ref('')

const departureOptions = computed(() => departures.value.map((entry) => ({
  label: `${entry.former_user_name} · ${entry.email} · 대기 ${entry.pending_count}건`,
  value: entry.id,
})))

const successorOptions = computed<UserOption[]>(() => {
  const query = successorFilter.value.trim().toLocaleLowerCase()
  return activeUsers.value
    .filter((user) => !user.is_blocked && !user.isBlocked && user.id !== detail.value?.former_user_id)
    .filter((user) => {
      const name = user.full_name || user.fullName || ''
      return !query || name.toLocaleLowerCase().includes(query) || user.email.toLocaleLowerCase().includes(query)
    })
    .map((user) => ({ label: `${user.full_name || user.fullName || user.email} · ${user.email}`, value: user.id }))
})

function filterSuccessors(value: string, update: (callback: () => void) => void) {
  update(() => { successorFilter.value = value })
}

function formatDate(value?: string | null): string {
  if (!value) return '-'
  return new Date(value).toLocaleString('ko-KR', {
    timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit',
  })
}

function stateLabel(state: Responsibility['state']): string {
  return ({ PENDING: '배정 대기', PROCESSING: '처리 중', ASSIGNED: '배정 완료', CLOSED: '배정 없이 종결', HISTORY: '완료 이력' })[state]
}

function stateColor(state: Responsibility['state']): string {
  return ({ PENDING: 'orange-8', PROCESSING: 'blue-grey', ASSIGNED: 'positive', CLOSED: 'grey-8', HISTORY: 'grey-7' })[state]
}

function statusLabel(status?: string | null): string {
  if (!status) return ''
  const labels: Record<string, string> = {
    DRAFT: '임시저장', SUBMITTED: '접수', REVIEWING: '검토 중', PENDING_INFO: '추가 확인 요청',
    REJECTED: '반려', APPROVED: '승인', ASSIGNED: '담당자 배정', IN_PROGRESS: '처리 중',
    COMPLETED: '처리 완료', CONFIRMING: '요청자 확인 중', CLOSED: '최종 완료',
    ON_HOLD: '보류', CANCELLED: '취소', TODO: '할 일', DONE: '완료',
    IN_REVIEW: '검토 중', OPEN: '열림', RESOLVED: '해결', IMPLEMENTED: '완료',
  }
  return labels[status.toUpperCase()] || status
}

function iconFor(kind: string): string {
  if (kind.includes('MENU')) return 'apps'
  if (kind.includes('MEMBER') || kind.includes('WORK')) return 'groups'
  if (kind.includes('ISSUE') || kind.includes('REQUEST')) return 'task_alt'
  if (kind.includes('DRIVE') || kind.includes('BOARD')) return 'description'
  return 'assignment'
}

async function loadDepartures() {
  loading.value = true
  try {
    const [departureResponse, userResponse] = await Promise.all([
      api.get<DepartureSummary[]>('/admin/users/departed'),
      api.get<ActiveUser[]>('/admin/users'),
    ])
    departures.value = departureResponse.data
    activeUsers.value = userResponse.data
    if (selectedDepartureId.value && departures.value.some((entry) => entry.id === selectedDepartureId.value)) {
      await loadDeparture(selectedDepartureId.value)
    } else {
      const firstDeparture = departures.value[0]
      if (firstDeparture) {
        selectedDepartureId.value = firstDeparture.id
        await loadDeparture(firstDeparture.id)
      } else {
        selectedDepartureId.value = null
        detail.value = null
      }
    }
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '퇴사자 인계 현황 조회 실패') })
  } finally {
    loading.value = false
  }
}

async function loadDeparture(id: string | null) {
  if (!id) {
    detail.value = null
    return
  }
  loading.value = true
  try {
    const response = await api.get<DepartureDetail>(`/admin/users/departed/${id}`)
    detail.value = response.data
    for (const item of response.data.items) {
      if (!(item.id in selectedSuccessors)) selectedSuccessors[item.id] = null
    }
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '퇴사자 상세 조회 실패') })
  } finally {
    loading.value = false
  }
}

async function assignItem(item: Responsibility) {
  if (!detail.value || !selectedSuccessors[item.id]) return
  assigningItem.value = item.id
  try {
    const response = await api.post<DepartureDetail>(
      `/admin/users/departed/${detail.value.id}/items/${item.id}/assign`,
      { user_id: selectedSuccessors[item.id] },
    )
    detail.value = response.data
    const summaryIndex = departures.value.findIndex((entry) => entry.id === response.data.id)
    if (summaryIndex >= 0) departures.value[summaryIndex] = response.data
    selectedSuccessors[item.id] = null
    $q.notify({ type: 'positive', message: '후임 담당자에게 업무를 배정했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '업무 배정 실패') })
  } finally {
    assigningItem.value = null
  }
}

function openCloseDialog(item: Responsibility) {
  closeTarget.value = item
  closeReason.value = ''
  closeDialog.value = true
}

async function closeItem() {
  const item = closeTarget.value
  if (!item || !detail.value || !closeReason.value.trim()) return
  closingItem.value = item.id
  try {
    const response = await api.post<DepartureDetail>(
      `/admin/users/departed/${detail.value.id}/items/${item.id}/close`,
      { reason: closeReason.value.trim() },
    )
    detail.value = response.data
    const summaryIndex = departures.value.findIndex((entry) => entry.id === response.data.id)
    if (summaryIndex >= 0) departures.value[summaryIndex] = response.data
    closeDialog.value = false
    closeTarget.value = null
    $q.notify({ type: 'positive', message: '배정 없이 인계를 종결했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '인계 종결 실패') })
  } finally {
    closingItem.value = null
  }
}

onMounted(() => {
  void loadDepartures()
})
</script>

<style scoped>
.summary-card { height: 100%; }
.summary-card .text-h6 { margin: 2px 0 0; }
.responsibility-row + .responsibility-row { border-top: 1px solid var(--q-separator-color, rgba(0, 0, 0, .12)); }
.min-width-0 { min-width: 0; }
.break-word { overflow-wrap: anywhere; }
.handover-controls { min-width: 230px; }
.close-dialog { width: min(520px, 90vw); }

@media (max-width: 599px) {
  .handover-controls { margin-top: 8px; }
  .summary-grid > div { padding-top: 4px; padding-bottom: 4px; }
}
</style>
