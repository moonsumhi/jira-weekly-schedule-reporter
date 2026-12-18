<template>
  <DialogFrame :embedded="embedded" :model-value="modelValue" :persistent="loading" @update:model-value="onDialogModelUpdate" @show="onDialogShow">
    <PmConfirmPanel v-if="discarding" title="저장하지 않은 변경사항이 있습니다"
      message="변경사항을 저장하지 않고 돌아가시겠습니까?" action="저장 안 함"
      @cancel="cancel" @confirm="emit('update:modelValue', false)" />
    <q-card v-show="!discarding && !(embedded && previewOpen)" class="issue-create-dialog">

      <!-- 헤더 -->
      <q-card-section class="issue-header row items-center no-wrap q-py-md q-px-lg">
        <q-btn v-if="embedded" flat dense round icon="arrow_back" class="q-mr-sm" aria-label="상세로 돌아가기" :disable="loading" @click="cancel" />
        <div class="col issue-heading">
          <div class="text-h6 text-weight-bold">{{ createdIssue ? '점검 작업 연결' : embedded ? '스케줄 추가' : '이슈 추가' }}</div>
          <div v-if="embedded && annualWork" class="text-caption text-grey-6 ellipsis">{{ annualWork.name }}</div>
        </div>
        <div v-if="reporterName" class="reporter ellipsis" :title="reporterName">보고자 <strong>{{ reporterName }}</strong></div>
        <q-btn v-if="!embedded" flat round dense icon="close" class="q-ml-sm" aria-label="닫기" :disable="loading" @click="onDialogModelUpdate(false)" />
      </q-card-section>

      <q-separator />
      <q-banner v-if="creationError" rounded class="creation-error q-mx-lg q-mt-md" role="alert">
        <template #avatar><q-icon name="error_outline" color="negative" /></template>
        <div v-if="createdIssue" class="text-weight-medium">
          {{ createdIssue.projectKey }}-{{ createdIssue.number }} 이슈는 생성되었습니다.
          점검 연결을 확인하지 못했으니 다시 시도해 주세요.
        </div>
        <div>{{ creationError }}</div>
      </q-banner>

      <div class="issue-create-layout">
        <fieldset class="issue-fields issue-primary" :disabled="fieldsLocked" :inert="fieldsLocked">
          <q-input
            ref="titleInputRef"
            v-model="form.title"
            label="제목 *"
            class="issue-title" outlined hide-bottom-space
          />
          <div class="issue-row issue-basics">
            <q-select :behavior="selectBehavior"
              v-model="form.type"
              :options="typeOptions"
              label="타입"
              outlined dense emit-value map-options
            >
              <template #prepend>
                <q-icon :name="typeIcon(form.type)" :color="typeColor(form.type)" size="18px" />
              </template>
            </q-select>
            <q-select :behavior="selectBehavior"
              v-model="form.priority"
              :options="priorityOptions"
              label="우선순위"
              outlined dense emit-value map-options
            >
              <template #prepend>
                <q-icon name="flag" :color="priorityColor(form.priority)" size="18px" />
              </template>
              <template #option="scope">
                <q-item v-bind="scope.itemProps">
                  <q-item-section avatar>
                    <q-icon name="flag" :color="priorityColor(scope.opt.value)" size="18px" />
                  </q-item-section>
                  <q-item-section>{{ scope.opt.label }}</q-item-section>
                </q-item>
              </template>
            </q-select>
            <q-select :behavior="selectBehavior"
              v-model="form.status"
              :options="statusOptions"
              label="상태"
              outlined dense emit-value map-options
            >
              <template #append><IssueStatusInfo /></template>
            </q-select>
          </div>
        </fieldset>

        <aside class="issue-settings" aria-label="이슈 설정">
          <fieldset class="issue-fields" :disabled="fieldsLocked" :inert="fieldsLocked">
            <legend>담당 및 일정</legend>
            <q-select :behavior="selectBehavior"
              ref="assigneeSelectRef"
              v-model="form.assigneeId"
              :options="filteredMemberOptions"
              :label="form.type === 'TASK' ? '담당자 *' : '담당자'"
              outlined dense emit-value map-options clearable use-input input-debounce="0"
              @filter="filterMembers"
              @keydown.enter.capture="selectMemberOnEnter"
            >
              <template #prepend>
                <q-icon name="person" color="grey-6" size="18px" />
              </template>
              <template #no-option><q-item><q-item-section>일치하는 담당자가 없습니다.</q-item-section></q-item></template>
            </q-select>
            <q-select v-if="form.type !== 'EPIC'" :behavior="selectBehavior"
              ref="epicSelectRef"
              v-model="form.epicId"
              :options="filteredEpicOptions"
              :label="form.type === 'TASK' ? '상위 Epic *' : '상위 Epic'"
              outlined dense emit-value map-options clearable use-input input-debounce="0"
              @filter="filterEpics"
              @keydown.enter.capture="selectEpicOnEnter"
            >
              <template #prepend>
                <q-icon name="bolt" color="purple" size="18px" />
              </template>
              <template #no-option><q-item><q-item-section>일치하는 Epic이 없습니다.</q-item-section></q-item></template>
            </q-select>
            <div class="issue-row">
              <q-input
                v-model="form.startDate"
                :label="form.type === 'TASK' ? '시작일 *' : '시작일'"
                outlined dense
                type="date"
                stack-label
              />
              <q-input
                v-model="form.dueDate"
                :label="form.type === 'TASK' ? '마감일 *' : '마감일'"
                outlined dense
                type="date"
                stack-label
              />
            </div>
            <div class="issue-row items-center">
              <q-input
                v-model.number="form.effortValue"
                label="공수 (일)"
                outlined dense
                type="number"
                :min="0"
                step="0.001"
              />
              <q-checkbox v-model="form.showOnDashboard" label="대시보드 D-Day 표시" dense>
                <q-tooltip>완료 처리 전까지 담당자 대시보드의 D-Day 카드에 마감일이 표시됩니다.</q-tooltip>
              </q-checkbox>
            </div>
          </fieldset>

          <div ref="linksPanel" class="issue-link-settings">
            <IssueLinkFields v-if="modelValue" :key="projectId" v-model="workAssets" v-model:enabled="inspectionEnabled"
              v-model:month="inspectionMonth"
              :project-id="projectId" :can-inspect="canInspect" :disable="loading" />
          </div>
        </aside>

        <fieldset class="issue-fields issue-writing" :disabled="fieldsLocked" :inert="fieldsLocked">
          <MarkdownEditor v-model="form.description" label="설명" :rows="5" />
          <IssueTags :description="form.description" preview />
          <div class="attachment-heading">
            <span>첨부파일</span>
            <span tabindex="0" class="file-help" :aria-label="ATTACHMENT_HINT">
              파일당 최대 100MB <q-icon name="info_outline" size="15px" />
              <q-tooltip>{{ ATTACHMENT_HINT }}</q-tooltip>
            </span>
          </div>
          <input ref="fileInputRef" type="file" multiple :accept="ATTACHMENT_ACCEPT" hidden @change="onFilesSelected" />
          <div v-if="attachments.length" class="attachment-list">
            <div
              v-for="(att, i) in attachments"
              :key="att.fileId"
              class="attachment-item row items-center q-gutter-xs"
            >
              <q-icon :name="fileIcon(att.contentType)" color="grey-7" size="18px" />
              <a v-if="att.contentType.startsWith('image/')"
                :href="att.url" target="_blank" class="attachment-name text-caption">{{ att.originalName }}</a>
              <span v-else class="attachment-name text-caption text-primary cursor-pointer" @click="openPreview(att)">
                {{ att.originalName }}
              </span>
              <span class="text-caption text-grey-5">({{ fmtSize(att.size) }})</span>
              <q-space />
              <q-btn flat dense round icon="close" size="sm" :aria-label="att.originalName + ' 삭제'" @click="removeAttachment(i)" />
            </div>
          </div>
          <button type="button" class="drop-zone" :class="{ 'drop-zone--active': isDragging }"
            :disabled="uploadingCount > 0" @click="triggerFileInput" @dragover.prevent="isDragging = true"
            @dragleave.prevent="isDragging = false" @drop.prevent="onDrop">
            <q-spinner v-if="uploadingCount" size="18px" />
            <q-icon v-else name="attach_file" size="18px" />
            <span>{{ uploadingCount ? '업로드 중…' : '파일 추가' }}</span>
            <span class="drop-hint">또는 여기에 끌어다 놓기</span>
          </button>
        </fieldset>
      </div>

      <q-separator />

      <!-- 하단 버튼 -->
      <q-card-actions align="right" class="q-pa-md q-gutter-x-sm">
        <q-btn flat :label="createdIssue ? '연결 없이 닫기' : '취소'" :disable="loading" @click="onDialogModelUpdate(false)" />
        <q-btn color="primary" :label="submitLabel" :loading="loading" :disable="loading || uploadingCount > 0" @click="submit" />
      </q-card-actions>

    </q-card>
    <AttachmentPreviewDialog :embedded="embedded" v-model="previewOpen" :attachment="previewAttachment" />
  </DialogFrame>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import DialogFrame from 'src/components/DialogFrame.vue'
import PmConfirmPanel from './PmConfirmPanel.vue'
import IssueTags from './IssueTags.vue'
import MarkdownEditor from 'src/components/MarkdownEditor.vue'
import { Dialog, Notify, type QInput, type QSelect } from 'quasar'
import {
  createIssue, updateIssue, listIssues, uploadAttachment,
  ISSUE_STATUSES, STATUS_LABEL,
  type IssueType, type IssueStatus, type IssuePriority, type Issue, type Attachment,
} from 'src/services/pm/issue'
import { listProjectMembers, type ProjectMember } from 'src/services/pm/project'
import { useAuthStore } from 'src/stores/auth'
import { getErrorMessage } from 'src/utils/http/error'
import AttachmentPreviewDialog from 'src/components/AttachmentPreviewDialog.vue'
import IssueStatusInfo from './IssueStatusInfo.vue'
import IssueLinkFields from './IssueLinkFields.vue'
import type { AssetLink } from 'src/services/assetLinks'
import { thisMonth } from 'src/services/inspection'
import { inspectionTargets, saveIssueInspection, sameAssetIds } from 'src/services/pm/issueInspection'

const props = defineProps<{
  embedded?: boolean
  annualWork?: { id: string; name: string } | undefined
  modelValue: boolean
  projectId: string
  initialEpicId?: string | null
}>()

const selectBehavior = computed(() => props.embedded ? 'menu' : 'default')
const emit = defineEmits<{
  'update:modelValue': [boolean]
  'created': [Issue]
  'updated': [Issue]
}>()

const ATTACHMENT_ACCEPT = '.jpg,.jpeg,.png,.gif,.webp,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.hwp,.hwpx,.txt,.csv,.zip,.mp4,.html,.htm,.log,.json,.xml,.yaml,.yml'
const ATTACHMENT_HINT = '지원 형식: 이미지, PDF, 워드/엑셀/파워포인트, 한글(HWP), TXT, CSV, ZIP, MP4, HTML, LOG, JSON, XML, YAML (최대 100MB)'

const auth = useAuthStore()
const router = useRouter()
const loading = ref(false)
let dismissSuccess: (() => void) | undefined
const createdIssue = ref<Issue | null>(null)
const creationError = ref('')
const canInspect = computed(() => !!(auth.me?.isAdmin || auth.me?.permissions?.includes('server_check')))
const inspectionEnabled = ref(false)
const inspectionMonth = ref(thisMonth())
const workAssets = ref<AssetLink[]>([])
const fieldsLocked = computed(() => loading.value || !!createdIssue.value)
const linksPanel = ref<HTMLElement>()
function showLinkSettings() {
  void nextTick(() => linksPanel.value?.scrollIntoView({ block: 'nearest' }))
}
const workAssetsChanged = computed(() => !!createdIssue.value && !sameAssetIds(createdIssue.value.linkedAssets ?? [], workAssets.value))
const submitLabel = computed(() => {
  if (createdIssue.value) return inspectionEnabled.value ? '점검 연결 재시도' : workAssetsChanged.value ? '자산 연결 저장' : '닫기'
  return inspectionEnabled.value ? '이슈 및 점검 작업 추가' : props.embedded ? '스케줄 추가' : '이슈 추가'
})
const titleInputRef = ref<QInput | null>(null)

// autofocus는 다이얼로그의 진입 트랜지션이 끝나기 전에 포커스를 걸어버려서,
// 트랜지션 중에 바로 한글을 입력하면 IME 조합이 깨져 첫 글자가 씹히거나
// 중복 입력되는 문제가 있었다. 트랜지션이 완전히 끝난 뒤(@show)에 포커스한다.
function onDialogShow() {
  void nextTick(() => titleInputRef.value?.focus())
}
const members = ref<ProjectMember[]>([])
const epics = ref<Issue[]>([])
const attachments = ref<Attachment[]>([])
const uploadingCount = ref(0)
const isDragging = ref(false)
const fileInputRef = ref<HTMLInputElement | null>(null)

const reporterName = computed(() => auth.me?.fullName || auth.me?.email || '')

const form = ref<{
  title: string
  type: IssueType
  priority: IssuePriority
  status: IssueStatus
  assigneeId: string | null
  epicId: string | null
  effortValue: number | null
  description: string
  startDate: string
  dueDate: string
  showOnDashboard: boolean
}>({
  title: '',
  type: 'TASK',
  priority: 'MEDIUM',
  status: 'BACKLOG',
  assigneeId: null,
  epicId: null,
  effortValue: null,
  description: '',
  startDate: '',
  dueDate: '',
  showOnDashboard: false,
})

const typeOptions = [
  { label: 'Epic', value: 'EPIC' },
  { label: 'Story', value: 'STORY' },
  { label: 'Task', value: 'TASK' },
]

const priorityOptions = [
  { label: '최고', value: 'HIGHEST' },
  { label: '높음', value: 'HIGH' },
  { label: '보통', value: 'MEDIUM' },
  { label: '낮음', value: 'LOW' },
  { label: '최저', value: 'LOWEST' },
]

const statusOptions = ISSUE_STATUSES.map(s => ({ label: STATUS_LABEL[s], value: s }))

const memberOptions = computed(() =>
  members.value.map(m => ({
    label: m.userName || m.userEmail,
    value: m.userId,
    searchText: `${m.userName ?? ''} ${m.userEmail ?? ''}`.toLowerCase(),
  }))
)
const epicOptions = computed(() =>
  [...epics.value]
    .sort((a, b) => (a.number ?? 0) - (b.number ?? 0))
    .map(e => ({ label: `#${e.number} ${e.title}`, value: e.id, searchText: `${e.number} ${e.title}`.toLowerCase() }))
)
const filteredMemberOptions = ref<{ label: string; value: string }[]>([])
const filteredEpicOptions = ref<{ label: string; value: string }[]>([])
const assigneeSelectRef = ref<QSelect | null>(null)
const epicSelectRef = ref<QSelect | null>(null)
const memberSearchQuery = ref('')
const epicSearchQuery = ref('')
watch(memberOptions, options => { filteredMemberOptions.value = options }, { immediate: true })
watch(epicOptions, options => { filteredEpicOptions.value = options }, { immediate: true })

function filterMembers(search: string, update: (callback: () => void) => void) {
  const query = search.trim().toLowerCase()
  memberSearchQuery.value = query
  update(() => {
    filteredMemberOptions.value = query
      ? memberOptions.value.filter(option => option.searchText.includes(query))
      : memberOptions.value
  })
}

function filterEpics(search: string, update: (callback: () => void) => void) {
  const query = search.trim().toLowerCase()
  epicSearchQuery.value = query
  update(() => {
    filteredEpicOptions.value = query
      ? epicOptions.value.filter(option => option.searchText.includes(query))
      : epicOptions.value
  })
}

function selectMemberOnEnter(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229 || !memberSearchQuery.value) return
  const exactMatches = memberOptions.value.filter(option => option.label.toLowerCase() === memberSearchQuery.value)
  const matches = exactMatches.length ? exactMatches : filteredMemberOptions.value
  if (matches.length !== 1) return
  event.preventDefault()
  event.stopPropagation()
  form.value.assigneeId = matches[0]!.value
  memberSearchQuery.value = ''
  assigneeSelectRef.value?.updateInputValue('', true)
  assigneeSelectRef.value?.hidePopup()
}

function selectEpicOnEnter(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229 || !epicSearchQuery.value) return
  const exactMatches = epicOptions.value.filter(option => option.label.toLowerCase() === epicSearchQuery.value)
  const matches = exactMatches.length ? exactMatches : filteredEpicOptions.value
  if (matches.length !== 1) return
  event.preventDefault()
  event.stopPropagation()
  form.value.epicId = matches[0]!.value
  epicSearchQuery.value = ''
  epicSelectRef.value?.updateInputValue('', true)
  epicSelectRef.value?.hidePopup()
}
function typeIcon(t: IssueType) {
  return { EPIC: 'bolt', STORY: 'menu_book', TASK: 'check_box_outline_blank', BUG: 'bug_report', SUB_TASK: 'radio_button_checked' }[t] ?? 'check_box_outline_blank'
}
function typeColor(t: IssueType) {
  return { EPIC: 'purple', STORY: 'green', TASK: 'primary', BUG: 'negative', SUB_TASK: 'teal' }[t] ?? 'grey'
}
function priorityColor(p: IssuePriority) {
  return { HIGHEST: 'red-9', HIGH: 'orange', MEDIUM: 'grey-6', LOW: 'blue-3', LOWEST: 'blue-2' }[p] ?? 'grey'
}

let projectOptionsRequest = 0
watch(() => props.projectId, async projectId => {
  const request = ++projectOptionsRequest
  members.value = []
  epics.value = []
  filteredMemberOptions.value = []
  filteredEpicOptions.value = []
  if (!projectId) return

  const [membersResult, epicsResult] = await Promise.allSettled([
    listProjectMembers(projectId),
    listIssues(projectId, { type: 'EPIC' }),
  ])
  if (request !== projectOptionsRequest || projectId !== props.projectId) return
  if (membersResult.status === 'fulfilled') members.value = membersResult.value
  if (epicsResult.status === 'fulfilled') epics.value = epicsResult.value
}, { immediate: true })

watch(() => props.modelValue, (open) => {
  if (open) {
    dismissSuccess?.()
    dismissSuccess = undefined
    createdIssue.value = null
    creationError.value = ''
    inspectionEnabled.value = false
    inspectionMonth.value = thisMonth()
    workAssets.value = []
    form.value = {
      title: props.annualWork?.name ?? '',
      type: 'TASK',
      priority: 'MEDIUM',
      status: 'BACKLOG',
      assigneeId: null,
      epicId: props.initialEpicId ?? null,
      effortValue: null,
      description: '',
      startDate: '',
      dueDate: '',
      showOnDashboard: !!props.annualWork,
    }
    attachments.value = []
    formSnapshot.value = JSON.stringify(form.value)
  }
})

// ESC/배경 클릭/취소·닫기 버튼으로 닫으려 할 때, 입력한 내용이 있으면 확인 없이
// 그냥 닫혀 작성 중이던 내용을 잃어버리는 걸 막기 위한 변경사항 추적
const formSnapshot = ref('')
const isDirty = computed(() =>
  JSON.stringify(form.value) !== formSnapshot.value || attachments.value.length > 0 || inspectionEnabled.value || workAssets.value.length > 0
)

const discarding = ref(false)
function cancel() {
  if (previewOpen.value) previewOpen.value = false
  else if (discarding.value) {
    discarding.value = false
    onDialogShow()
  } else onDialogModelUpdate(false)
}
defineExpose({ cancel })

function onDialogModelUpdate(val: boolean) {
  if (loading.value) return
  if (val) {
    emit('update:modelValue', true)
    return
  }
  if ((createdIssue.value && !workAssetsChanged.value) || (!createdIssue.value && !isDirty.value)) {
    emit('update:modelValue', false)
    return
  }
  if (props.embedded) {
    discarding.value = true
    return
  }
  Dialog.create({
    title: '저장하지 않은 변경사항이 있습니다',
    message: '저장하지 않고 닫으시겠습니까?',
    cancel: { label: '취소', flat: true },
    ok: { label: '닫기', color: 'negative' },
  }).onOk(() => emit('update:modelValue', false))
}

function triggerFileInput() {
  fileInputRef.value?.click()
}

async function uploadFiles(files: File[]) {
  for (const file of files) {
    uploadingCount.value++
    try {
      const att = await uploadAttachment(file)
      attachments.value.push(att)
    } catch (e) {
      Notify.create({ type: 'negative', message: `${file.name}: ${getErrorMessage(e, '업로드 실패')}` })
    } finally {
      uploadingCount.value--
    }
  }
}

function onFilesSelected(e: Event) {
  const files = Array.from((e.target as HTMLInputElement).files ?? [])
  if (fileInputRef.value) fileInputRef.value.value = ''
  void uploadFiles(files)
}

function onDrop(e: DragEvent) {
  isDragging.value = false
  const files = Array.from(e.dataTransfer?.files ?? [])
  void uploadFiles(files)
}

function removeAttachment(index: number) {
  attachments.value.splice(index, 1)
}

const previewOpen = ref(false)
const previewAttachment = ref<Attachment | null>(null)
function openPreview(att: Attachment) {
  previewAttachment.value = att
  previewOpen.value = true
}

function fileIcon(contentType: string) {
  if (contentType.startsWith('image/')) return 'image'
  if (contentType.startsWith('video/')) return 'movie'
  if (contentType === 'application/pdf') return 'picture_as_pdf'
  if (contentType.includes('spreadsheet') || contentType.includes('excel')) return 'table_chart'
  if (contentType.includes('word')) return 'description'
  if (contentType.includes('powerpoint') || contentType.includes('presentation')) return 'slideshow'
  if (contentType === 'text/html' || contentType === 'application/json' || contentType.includes('xml')) return 'code'
  if (contentType === 'text/plain' || contentType === 'text/csv') return 'article'
  return 'attach_file'
}

function fmtSize(bytes: number) {
  if (bytes < 1024) return `${bytes}B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)}MB`
}

async function submit() {
  if (loading.value || uploadingCount.value > 0) return
  if (createdIssue.value && !inspectionEnabled.value && !workAssetsChanged.value) {
    emit('update:modelValue', false)
    return
  }
  if (!createdIssue.value && !form.value.title.trim()) {
    Notify.create({ type: 'warning', message: '제목은 필수입니다.' })
    return
  }
  if (!createdIssue.value && form.value.type === 'TASK' && (!form.value.startDate || !form.value.dueDate || !form.value.assigneeId || !form.value.epicId)) {
    Notify.create({ type: 'warning', message: 'Task 타입은 담당자, 상위 Epic, 시작일, 마감일이 필수입니다.' })
    return
  }
  const addInspection = canInspect.value && inspectionEnabled.value
  if (addInspection && !/^20\d{2}-(0[1-9]|1[0-2])$/.test(inspectionMonth.value)) {
    showLinkSettings()
    Notify.create({ type: 'warning', message: '점검 월을 선택해 주세요.' })
    return
  }
  loading.value = true
  creationError.value = ''
  try {
    const assetIds = workAssets.value.map(a => a.id)
    const targets = addInspection ? await inspectionTargets(assetIds) : null
    if (!createdIssue.value) {
      const created = await createIssue(props.projectId, {
        ...(props.annualWork ? { annual_work_id: props.annualWork.id } : {}),
        title: form.value.title.trim(),
        type: form.value.type,
        priority: form.value.priority,
        status: form.value.status,
        ...(form.value.assigneeId ? { assignee_id: form.value.assigneeId } : {}),
        ...(form.value.epicId ? { epic_id: form.value.epicId } : {}),
        ...(typeof form.value.effortValue === 'number' ? { effort_md: `${form.value.effortValue} 일` } : {}),
        ...(form.value.description ? { description: form.value.description } : {}),
        ...(form.value.startDate ? { start_date: new Date(form.value.startDate).toISOString() } : {}),
        ...(form.value.dueDate ? { due_date: new Date(form.value.dueDate).toISOString() } : {}),
        show_on_dashboard: form.value.showOnDashboard,
        asset_ids: assetIds,
        attachments: attachments.value.map(a => ({
          file_id: a.fileId,
          original_name: a.originalName,
          url: a.url,
          size: a.size,
          content_type: a.contentType,
        })),
      })
      createdIssue.value = created
      emit('created', created)
    } else if (workAssetsChanged.value) {
      createdIssue.value = await updateIssue(props.projectId, createdIssue.value.id, { asset_ids: assetIds })
      emit('updated', createdIssue.value)
    }
    if (targets) {
      await saveIssueInspection({
        month: inspectionMonth.value,
        issue_id: createdIssue.value.id,
        ...targets,
      })
    }
    emit('update:modelValue', false)
    const savedMonth = inspectionMonth.value
    const savedIssueId = createdIssue.value.id
    dismissSuccess = Notify.create({
      type: 'positive',
      message: addInspection ? `${Number(savedMonth.slice(5))}월 서버 점검에 이슈를 추가했습니다.` : '이슈가 추가되었습니다.',
      ...(addInspection ? {
        timeout: 8000,
        actions: [{ label: '월간 작업 보기', color: 'white', handler: () => {
          void router.push({ path: '/inspection/tasks', query: { month: savedMonth, issue_id: savedIssueId } })
        } }],
      } : {}),
    })
  } catch (e) {
    if (addInspection || workAssetsChanged.value) showLinkSettings()
    creationError.value = getErrorMessage(e, '저장하지 못했습니다. 다시 시도해 주세요.')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.issue-create-dialog {
  display: flex;
  flex-direction: column;
  width: 1080px;
  max-width: calc(100vw - 48px);
  color: var(--bo-text);
  font-size: 14px;
}
.issue-header, .issue-create-dialog > .q-card__actions { flex-shrink: 0; }
.issue-heading { min-width: 0; }
.issue-heading .text-h6 { line-height: 1.4; }
.reporter { max-width: 40%; margin-left: 12px; color: var(--bo-muted); font-size: 13px; }
.reporter strong { margin-left: 6px; color: var(--bo-secondary); font-weight: 550; }
.creation-error { background: var(--bo-surface-subtle); color: var(--bo-danger); flex-shrink: 0; }

.issue-create-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 404px;
  grid-template-rows: auto minmax(0, 1fr);
  height: 608px;
  min-height: 0;
}
.issue-fields {
  min-width: 0;
  margin: 0;
  border: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.issue-fields > * { flex-shrink: 0; min-width: 0; }
.issue-fields:disabled { opacity: 0.65; }
.issue-primary { padding: 20px 24px 0; }
.issue-title :deep(.q-field__native) { font-size: 17px; font-weight: 600; }
.issue-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.issue-row > * { min-width: 0; }
.issue-basics { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.issue-writing { padding: 16px 24px 20px; overflow-y: auto; gap: 16px; }
.issue-settings {
  grid-column: 2;
  grid-row: 1 / 3;
  min-width: 0;
  padding: 20px;
  background: var(--bo-surface-subtle);
  border-left: 1px solid var(--bo-border);
  overflow-y: auto;
}
.issue-settings, .issue-writing { scrollbar-width: thin; scrollbar-color: var(--bo-border-strong) transparent; }
.issue-settings legend, .issue-writing :deep(.tui-label), .attachment-heading {
  font-size: 14px;
  font-weight: 650;
  line-height: 1.5;
  color: var(--bo-text);
  padding: 0;
  margin: 0;
}
.issue-settings legend { padding-bottom: 12px; }
.issue-writing :deep(.tui-label) { margin-bottom: 8px; }
.issue-link-settings { padding-top: 8px; margin-top: 16px; border-top: 1px solid var(--bo-border); }

.attachment-heading { display: flex; align-items: center; justify-content: space-between; margin-bottom: -8px; }
.file-help { font-size: 12px; font-weight: 400; color: var(--bo-muted); }
.drop-zone {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: center;
  border: 1px dashed var(--bo-border-strong);
  border-radius: var(--bo-control-radius);
  background: var(--bo-surface);
  padding: 14px;
  cursor: pointer;
  color: var(--bo-accent-ink);
  font: inherit;
  font-weight: 600;
}
.drop-zone:hover, .drop-zone--active { border-color: var(--bo-accent-ink); background: var(--bo-accent-soft); }
.drop-hint { font-size: 13px; color: var(--bo-muted); font-weight: 400; }
.attachment-list { border: 1px solid var(--bo-border); border-radius: var(--bo-control-radius); }
.attachment-item { padding: 6px 10px; }
.attachment-item + .attachment-item { border-top: 1px solid var(--bo-border); }
.attachment-name {
  color: var(--bo-accent-ink);
  text-decoration: none;
  max-width: 65%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.attachment-name:hover { text-decoration: underline; }
@media (min-width: 980px) and (max-height: 800px) {
  .issue-header, .issue-create-dialog > .q-card__actions { padding-block: 12px; }
  .issue-primary { padding-top: 16px; }
  .issue-writing { padding-block: 12px 16px; gap: 12px; }
  .issue-settings { padding-block: 16px; }
}
@media (max-width: 979px) {
  .issue-create-dialog { width: 720px; max-width: calc(100vw - 32px); }
  .issue-create-layout { height: 78dvh; overflow-y: auto; display: block; }
  .issue-settings, .issue-writing { padding: 16px 20px; overflow: visible; }
  .issue-settings { background: var(--bo-surface); border: 0; padding-bottom: 0; }
  .issue-primary { padding: 16px 20px 0; }
}
@media (max-width: 599px) {
  .issue-header, .issue-primary, .issue-writing, .issue-settings { padding-inline: 16px; }
  .issue-basics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .issue-basics > :last-child { grid-column: 1 / -1; }
}
@media (max-width: 379px) {
  .issue-row { grid-template-columns: minmax(0, 1fr); }
  .drop-hint { display: none; }
}
</style>
