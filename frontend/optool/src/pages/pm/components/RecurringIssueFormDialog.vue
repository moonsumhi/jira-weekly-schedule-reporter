<template>
    <!-- 생성/수정 다이얼로그 -->
    <DialogFrame v-model="editDialog" :embedded="embedded" :persistent="saving">
      <q-card class="ri-dialog" :class="{ 'ri-dialog--dark': $q.dark.isActive, 'ri-dialog--embedded': embedded }">
        <q-card-section class="q-px-lg q-pt-md q-pb-none">
          <div class="row items-center">
            <q-btn v-if="embedded" dense flat round icon="arrow_back" aria-label="반복 규칙 목록으로 돌아가기"
              class="q-mr-sm" :disable="saving" @click="cancel" />
            <div class="text-h6 text-weight-bold">{{ editingId ? '반복 업무 수정' : '반복 업무 추가' }}</div>
          </div>
          <div class="text-caption text-grey-6">
            {{ annualWorkId ? '규칙은 매년 유지되며 선택한 연도의 회차만 연간 업무에 연결됩니다.' : '매월 또는 매년 지정한 날에 이슈가 자동 생성됩니다' }}
          </div>
        </q-card-section>
        <q-separator class="q-mt-md" />

        <q-card-section class="q-px-lg q-pt-md q-pb-md ri-body">
          <!-- 기본 정보 -->
          <div class="section-label q-mb-sm">기본 정보</div>
          <div class="ri-fields">
            <q-input :autofocus="embedded && !$q.platform.is.mobile" v-model="form.name" label="반복 업무 이름 *" outlined dense placeholder="예: 월간 정기배포" />
            <q-select :behavior="selectBehavior"
              v-model="form.projectId"
              :options="projectOptions"
              emit-value map-options
              label="프로젝트 *"
              outlined dense :disable="!!editingId"
              @update:model-value="onProjectChange"
            />
          </div>

          <q-separator class="q-my-lg" />

          <!-- 이슈 내용 -->
          <div class="section-label q-mb-sm">생성될 이슈 내용</div>
          <div class="ri-fields">
            <q-input v-model="form.title" label="제목 베이스 *" outlined dense placeholder="예: 정기배포"
              hint="생성 시 뒤에 회차가 붙습니다 → '정기배포 - 8월 1차'" />
            <div class="ri-row">
              <q-select :behavior="selectBehavior" v-model="form.type" :options="TYPE_OPTIONS" emit-value map-options
                label="유형" outlined dense class="col" />
              <q-select :behavior="selectBehavior" v-model="form.priority" :options="PRIORITY_OPTIONS" emit-value map-options
                label="우선순위" outlined dense class="col" />
            </div>
            <q-select :behavior="selectBehavior"
              v-model="form.assigneeId"
              :options="memberOptions"
              emit-value map-options clearable
              :label="form.showOnDashboard ? '담당자 *' : '담당자'"
              outlined dense />
            <q-input v-model="form.description" label="설명" type="textarea"
              outlined dense autogrow input-style="min-height: 60px" />
            <IssueTags :description="form.description" preview />
            <div class="ri-check">
              <q-checkbox v-model="form.showOnDashboard" dense label="대시보드 D-Day 표시" />
              <div v-if="form.showOnDashboard" class="ri-check-note text-caption text-grey-6">
                D-Day는 담당자 대시보드에만 표시됩니다. 담당자를 지정해 주세요.
              </div>
            </div>
          </div>

          <q-separator class="q-my-lg" />

          <!-- 반복 규칙 -->
          <div class="section-label q-mb-sm">반복 규칙</div>
          <div class="ri-fields">
            <div class="ri-row">
              <q-select :behavior="selectBehavior" v-model="form.freq" :options="FREQ_OPTIONS" emit-value map-options
                label="반복 주기 *" outlined dense class="col" />
              <q-select :behavior="selectBehavior" v-if="form.freq === 'yearly'" v-model="form.month" :options="monthOptions"
                emit-value map-options label="반복할 월 *" outlined dense class="col" />
            </div>
            <q-btn-toggle
              v-model="form.mode"
              :options="MODE_OPTIONS"
              spread no-caps unelevated
              toggle-color="primary"
              :color="$q.dark.isActive ? 'blue-grey-9' : 'grey-3'"
              :text-color="$q.dark.isActive ? 'blue-grey-1' : 'grey-8'"
            />

            <!-- 날짜 지정 -->
            <q-select :behavior="selectBehavior"
              v-if="form.mode === 'day_of_month'"
              v-model="form.daysOfMonth"
              :options="dayOptions"
              multiple use-chips
              :label="form.freq === 'yearly' ? `${form.month}월 회차일 *` : '매월 회차일 *'"
              outlined dense hide-bottom-space class="ri-date-field"
              hint="해당 월에 없는 날짜는 건너뜁니다. 2월 29일은 윤년에만 생성됩니다."
            />

            <!-- 요일 지정 -->
            <template v-else>
              <div class="ri-row">
                <q-select :behavior="selectBehavior" v-model="form.weeks" :options="WEEK_OPTIONS" emit-value map-options
                  multiple use-chips label="몇 번째 *" outlined dense class="col" />
                <q-select :behavior="selectBehavior" v-model="form.weekdaysSel" :options="WEEKDAY_OPTIONS" emit-value map-options
                  multiple use-chips label="요일 *" outlined dense class="col" />
              </div>
              <div class="text-caption text-grey-6" style="margin-top:-2px">
                <span v-if="weekdaySummary">→ {{ rulePeriod(form) }} {{ weekdaySummary }}</span>
                <span v-else>몇 번째와 요일을 고르면 조합됩니다 (예: 1번째 + 목 → 첫 목요일)</span>
              </div>
            </template>

            <div class="ri-row">
              <q-input v-model="form.time" label="시각" outlined dense mask="##:##" placeholder="09:00" class="col">
                <template #prepend><q-icon name="schedule" size="18px" color="grey-6" /></template>
              </q-input>
              <q-input v-model.number="form.leadDays" type="number" min="0" max="60"
                label="며칠 전 생성" outlined dense class="col"
                suffix="일 전" hint="0 = 당일 생성" />
            </div>
          </div>

          <q-separator class="q-my-lg" />

          <!-- 옵션 -->
          <div class="section-label q-mb-sm">옵션</div>
          <div class="column q-gutter-y-md">
            <div>
              <q-toggle v-model="form.includeInInspection" color="teal"
                label="해당 월 서버 점검에 포함" />
              <div class="text-caption text-grey-6 q-ml-md">
                이후 생성되는 회차를 회차일이 속한 달의 공통 점검 작업으로 등록합니다.
                기존 회차의 포함 여부는 서버 점검에서 변경할 수 있습니다.
              </div>
            </div>
            <q-toggle v-model="form.autoEnabled" color="primary"
              label="자동 생성 (매일 스케줄러가 도래한 회차를 자동으로 만듭니다)" />
            <q-toggle v-model="form.active" color="positive"
              label="활성 (끄면 자동·수동 생성 모두 중단)" />
          </div>
        </q-card-section>

        <q-separator />
        <q-card-actions align="right" class="q-px-lg q-py-md">
          <q-btn flat label="취소" color="grey-7" :disable="saving" @click="cancel" />
          <q-btn unelevated color="primary" label="저장" :loading="saving" @click="save" />
        </q-card-actions>
      </q-card>
    </DialogFrame>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import IssueTags from './IssueTags.vue'
import DialogFrame from 'src/components/DialogFrame.vue'
import { useQuasar } from 'quasar'
import { getErrorMessage } from 'src/utils/http/error'
import { listProjectMembers, type Project, type ProjectMember } from 'src/services/pm/project'
import type { IssueType, IssuePriority } from 'src/services/pm/issue'
import { createRecurringTemplate, updateRecurringTemplate, type RecurringIssueTemplate, type TemplatePayload } from 'src/services/pm/recurringIssue'
import { rulePeriod, WEEK_LABEL, WEEKDAY_LABEL } from 'src/utils/pm/recurringRule'

const props = defineProps<{ projects: Project[]; embedded?: boolean }>()
const selectBehavior = computed(() => props.embedded ? 'menu' : 'default')
const emit = defineEmits<{ saved: []; cancel: [] }>()
const $q = useQuasar()
const annualWorkId = ref<string>()
const saving = ref(false)
const members = ref<ProjectMember[]>([])
const projectOptions = computed(() => props.projects.map((p) => ({ label: `${p.key} · ${p.name}`, value: p.id })))
const memberOptions = computed(() =>
  members.value.map((m) => ({ label: `${m.userName} (${m.userEmail})`, value: m.userId })),
)

const TYPE_OPTIONS = [
  { label: '작업', value: 'TASK' },
  { label: '스토리', value: 'STORY' },
  { label: '버그', value: 'BUG' },
  { label: '하위작업', value: 'SUB_TASK' },
  { label: '에픽', value: 'EPIC' },
]
const PRIORITY_OPTIONS = [
  { label: '최고', value: 'HIGHEST' },
  { label: '높음', value: 'HIGH' },
  { label: '보통', value: 'MEDIUM' },
  { label: '낮음', value: 'LOW' },
  { label: '최저', value: 'LOWEST' },
]
const dayOptions = Array.from({ length: 31 }, (_, i) => i + 1)
const monthOptions = Array.from({ length: 12 }, (_, i) => ({ label: `${i + 1}월`, value: i + 1 }))
const FREQ_OPTIONS = [
  { label: '매월', value: 'monthly' },
  { label: '매년', value: 'yearly' },
]
const MODE_OPTIONS = [
  { label: '날짜 지정', value: 'day_of_month' },
  { label: '요일 지정', value: 'weekday' },
]
// "N번째 요일" = 그 달에 해당 요일이 N번째로 등장하는 날 (달력 줄 수가 아님).
// iCal/Google 캘린더 등과 동일한 표준 방식이라 라벨도 "1번째 …"로 표기한다.
const WEEK_OPTIONS = [
  { label: '1번째', value: 1 },
  { label: '2번째', value: 2 },
  { label: '3번째', value: 3 },
  { label: '4번째', value: 4 },
  { label: '5번째', value: 5 },
  { label: '마지막', value: -1 },
]
const WEEKDAY_OPTIONS = [
  { label: '월', value: 0 },
  { label: '화', value: 1 },
  { label: '수', value: 2 },
  { label: '목', value: 3 },
  { label: '금', value: 4 },
  { label: '토', value: 5 },
  { label: '일', value: 6 },
]
const editDialog = ref(false)
const editingId = ref<string | null>(null)
type RuleMode = 'day_of_month' | 'weekday'
type FormState = {
  name: string
  projectId: string
  title: string
  type: IssueType
  priority: IssuePriority
  assigneeId: string | null
  description: string
  labelIds?: string[]
  showOnDashboard: boolean
  freq: 'monthly' | 'yearly'
  month: number
  mode: RuleMode
  daysOfMonth: number[]
  weeks: number[]
  weekdaysSel: number[]
  time: string
  leadDays: number
  includeInInspection: boolean
  autoEnabled: boolean
  active: boolean
}

const form = ref<FormState>({
  name: '',
  projectId: '',
  title: '',
  type: 'TASK',
  priority: 'MEDIUM',
  assigneeId: null,
  description: '',
  showOnDashboard: false,
  freq: 'monthly',
  month: new Date().getMonth() + 1,
  mode: 'day_of_month',
  daysOfMonth: [],
  weeks: [],
  weekdaysSel: [],
  time: '09:00',
  leadDays: 0,
  includeInInspection: false,
  autoEnabled: true,
  active: true,
})

function resetForm() {
  form.value = {
    name: '', projectId: '', title: '', type: 'TASK', priority: 'MEDIUM',
    assigneeId: null, description: '', showOnDashboard: false,
    freq: 'monthly', month: new Date().getMonth() + 1,
    mode: 'day_of_month', daysOfMonth: [],
    weeks: [], weekdaysSel: [], time: '09:00',
    leadDays: 0, includeInInspection: false, autoEnabled: true, active: true,
  }
}

// 요일 지정 조합 미리보기 ("1번째 월요일 · 3번째 월요일")
const weekdaySummary = computed(() => {
  const parts: string[] = []
  for (const w of form.value.weeks) {
    for (const d of form.value.weekdaysSel) {
      parts.push(`${WEEK_LABEL[w]} ${WEEKDAY_LABEL[d]}요일`)
    }
  }
  return parts.join(' · ')
})

async function onProjectChange(pid: string | null) {
  members.value = []
  form.value.assigneeId = null
  if (pid) {
    try {
      members.value = await listProjectMembers(pid)
    } catch { /* 멤버 조회 실패는 무시 (담당자 선택만 비게 됨) */ }
  }
}

function openCreate(work?: { id: string; name: string }) {
  resetForm()
  annualWorkId.value = work?.id
  if (work) {
    form.value.name = work.name
    form.value.title = work.name
    form.value.showOnDashboard = true
  }
  editingId.value = null
  editDialog.value = true
}

async function openEdit(row: RecurringIssueTemplate) {
  annualWorkId.value = undefined
  editingId.value = row.id
  form.value = {
    name: row.name,
    projectId: row.projectId,
    title: row.blueprint.title,
    type: row.blueprint.type,
    priority: row.blueprint.priority,
    assigneeId: row.blueprint.assigneeId,
    description: row.blueprint.description ?? '',
    labelIds: row.blueprint.labelIds ?? [],
    showOnDashboard: row.blueprint.showOnDashboard,
    freq: row.rule.freq ?? 'monthly',
    month: row.rule.month ?? new Date().getMonth() + 1,
    mode: row.rule.mode ?? 'day_of_month',
    daysOfMonth: [...(row.rule.daysOfMonth ?? [])],
    weeks: [...new Set((row.rule.weekdays ?? []).map(w => w.week))],
    weekdaysSel: [...new Set((row.rule.weekdays ?? []).map(w => w.weekday))],
    time: row.rule.time,
    leadDays: row.leadDays,
    includeInInspection: row.includeInInspection ?? false,
    autoEnabled: row.autoEnabled,
    active: row.active,
  }
  await onProjectChange(row.projectId)
  form.value.assigneeId = row.blueprint.assigneeId
  editDialog.value = true
}

function buildPayload(): TemplatePayload {
  return {
    name: form.value.name.trim(),
    project_id: form.value.projectId,
    blueprint: {
      title: form.value.title.trim(),
      description: form.value.description || null,
      type: form.value.type,
      priority: form.value.priority,
      assignee_id: form.value.assigneeId,
      label_ids: form.value.labelIds ?? [],
      show_on_dashboard: form.value.showOnDashboard,
    },
    rule: {
      freq: form.value.freq,
      month: form.value.freq === 'yearly' ? form.value.month : null,
      mode: form.value.mode,
      days_of_month: form.value.mode === 'day_of_month'
        ? [...form.value.daysOfMonth].sort((a, b) => a - b)
        : [],
      weekdays: form.value.mode === 'weekday'
        ? form.value.weeks.flatMap(w => form.value.weekdaysSel.map(d => ({ week: w, weekday: d })))
        : [],
      time: form.value.time,
    },
    lead_days: form.value.leadDays || 0,
    include_in_inspection: form.value.includeInInspection,
    auto_enabled: form.value.autoEnabled,
    active: form.value.active,
  }
}

async function save() {
  const ruleSet = form.value.mode === 'day_of_month'
    ? form.value.daysOfMonth.length > 0
    : form.value.weeks.length > 0 && form.value.weekdaysSel.length > 0
  if (!form.value.name.trim() || !form.value.projectId || !form.value.title.trim() || !ruleSet) {
    $q.notify({
      type: 'warning',
      message: form.value.mode === 'weekday'
        ? '이름·프로젝트·제목과 몇 번째·요일은 필수입니다.'
        : '이름·프로젝트·제목·회차일은 필수입니다.',
    })
    return
  }
  if (form.value.showOnDashboard && !form.value.assigneeId) {
    $q.notify({
      type: 'warning',
      message: 'D-Day 표시는 담당자 대시보드에만 노출됩니다. 담당자를 지정해 주세요.',
    })
    return
  }
  saving.value = true
  try {
    const payload = buildPayload()
    if (editingId.value) {
      await updateRecurringTemplate(editingId.value, {
        name: payload.name,
        blueprint: payload.blueprint,
        rule: payload.rule,
        lead_days: payload.lead_days,
        include_in_inspection: payload.include_in_inspection,
        auto_enabled: payload.auto_enabled,
        active: payload.active,
      })
    } else {
      if (annualWorkId.value) payload.annual_work_id = annualWorkId.value
      await createRecurringTemplate(payload)
    }
    $q.notify({ type: 'positive', message: '저장되었습니다.' })
    editDialog.value = false
    emit('saved')
  } catch (e) {
    $q.notify({ type: 'negative', message: getErrorMessage(e, '저장 실패') })
  } finally {
    saving.value = false
  }
}

function cancel() {
  if (saving.value) return
  editDialog.value = false
  emit('cancel')
}
defineExpose({ openCreate, openEdit, cancel })
</script>

<style scoped>
.ri-dialog {
  width: 560px;
  max-width: 95vw;
}
.ri-dialog--embedded { display: flex; flex-direction: column; }
.ri-dialog--embedded .ri-body { min-height: 0; }
.ri-dialog--embedded .q-card__actions { flex: none; }
.ri-body {
  max-height: 72vh;
  overflow-y: auto;
}
/* 섹션 내 필드들 세로 간격 — 필드가 자체 하단 메시지 공간(~20px)을
   가지므로 gap 은 소폭만. (과하면 hint 없는 필드 사이가 텅 비어 보임) */
.ri-fields {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
/* 2컬럼 한 줄 (필드 폭·시작 위치 일치) */
.ri-row {
  display: flex;
  gap: 16px;
}
.ri-row > .col {
  flex: 1 1 0;
  min-width: 0;
}
/* D-Day 체크박스 — 위 필드와 구분되도록 얇은 구분선 + 여백 */
.ri-check {
  margin-top: 2px;
  padding-top: 12px;
  border-top: 1px solid #eee;
}
/* 체크박스 밑 주의사항 — 체크박스 라벨 글자와 시작선 맞춤 */
.ri-check-note {
  margin-top: 4px;
  padding-left: 34px;
}
.section-label {
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: #9e9e9e;
}
.ri-dialog--dark .section-label,
.ri-dialog--dark :deep(.text-grey-6) {
  color: #aebbd0 !important;
}
.ri-dialog--dark .ri-check {
  border-top-color: #334155;
}
</style>
