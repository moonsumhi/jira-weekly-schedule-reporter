<template>
  <q-page class="q-pa-md bo-page recurring-issue-page">
    <div class="row items-center q-gutter-sm q-mb-md bo-page-heading">
      <div class="col">
        <div role="heading" aria-level="1" class="text-h6 bo-page-title">반복 업무</div>
        <p class="bo-page-description">
          규칙을 정해두면 매일 09시에 도래한 회차 이슈가 자동 생성됩니다
        </p>
      </div>
      <q-space />
      <q-select
        v-model="filterProjectId"
        :options="projectOptions"
        emit-value
        map-options
        clearable
        dense
        outlined
        label="프로젝트 필터"
        style="min-width: 200px"
        @update:model-value="load"
      />
      <q-btn color="primary" icon="add" label="반복 업무 추가" @click="editor?.openCreate()" />
    </div>

    <q-card bordered flat>
      <q-table
        :rows="filteredRows"
        :columns="columns"
        row-key="id"
        :loading="loading"
        flat
        :pagination="{ rowsPerPage: 10 }"
      >
        <template #body-cell-name="props">
          <q-td :props="props">
            <div class="text-weight-medium">{{ props.row.name }}</div>
            <div class="text-caption text-grey-6">{{ props.row.blueprint.title }}</div>
          </q-td>
        </template>

        <template #body-cell-project="props">
          <q-td :props="props">
            {{ projectName(props.row.projectId) }}
          </q-td>
        </template>

        <template #body-cell-rule="props">
          <q-td :props="props">
            <span>{{ rulePeriod(props.row.rule) }} {{ ruleSummary(props.row.rule) }} {{ props.row.rule.time }}</span>
            <div v-if="props.row.leadDays" class="text-caption text-grey-6">
              {{ props.row.leadDays }}일 전 생성
            </div>
          </q-td>
        </template>

        <template #body-cell-state="props">
          <q-td :props="props">
            <q-badge :color="props.row.active ? 'positive' : 'grey-5'" outline class="q-mr-xs">
              {{ props.row.active ? '활성' : '비활성' }}
            </q-badge>
            <q-badge :color="props.row.autoEnabled ? 'primary' : 'grey-5'" outline>
              {{ props.row.autoEnabled ? '자동' : '수동만' }}
            </q-badge>
            <q-badge v-if="props.row.includeInInspection" color="teal" outline class="q-ml-xs">서버 점검 포함</q-badge>
          </q-td>
        </template>

        <template #body-cell-actions="props">
          <q-td :props="props">
            <q-btn dense flat icon="playlist_add" color="teal-7" @click="openGenerate(props.row)">
              <q-tooltip>회차 생성</q-tooltip>
            </q-btn>
            <q-btn dense flat icon="edit" color="primary" @click="editor?.openEdit(props.row)">
              <q-tooltip>수정</q-tooltip>
            </q-btn>
            <q-btn dense flat icon="delete" color="negative" @click="confirmDelete(props.row)">
              <q-tooltip>삭제</q-tooltip>
            </q-btn>
          </q-td>
        </template>

        <template #no-data>
          <div class="full-width text-center q-pa-lg text-grey-6">
            등록된 반복 업무가 없습니다. "반복 업무 추가"로 규칙을 만들어 보세요.
          </div>
        </template>
      </q-table>
    </q-card>

    <RecurringIssueFormDialog ref="editor" :projects="projects" @saved="load" />

    <!-- 회차 생성 다이얼로그 -->
    <q-dialog v-model="genDialog">
      <q-card class="ri-dialog" :class="{ 'ri-dialog--dark': $q.dark.isActive }">
        <q-card-section class="q-px-lg q-pt-md q-pb-none">
          <div class="text-h6 text-weight-bold">회차 생성</div>
          <div class="text-caption text-grey-6">{{ genTarget?.name }} · 선택한 월의 회차를 만듭니다</div>
        </q-card-section>
        <q-separator class="q-mt-md" />

        <q-card-section class="q-px-lg q-pt-md q-pb-md">
          <!-- 대상 월 -->
          <div class="section-label q-mb-sm">대상 월</div>
          <div class="ri-row">
            <q-input v-model.number="genYear" type="number" label="연도" outlined dense
              class="col" @update:model-value="loadPreview" />
            <q-select v-model="genMonth" :options="monthOptions" emit-value map-options label="월"
              outlined dense class="col" :disable="genTarget?.rule.freq === 'yearly'"
              @update:model-value="loadPreview" />
          </div>
          <div v-if="genTarget?.rule.freq === 'yearly'" class="text-caption text-grey-6 q-mt-sm">
            매년 {{ genMonth }}월에 반복됩니다. 생성할 연도를 선택하세요.
          </div>

          <div v-if="genTarget?.includeInInspection" class="text-caption text-teal q-mt-sm">
            새 회차는 선택한 월의 서버 점검에 공통 작업으로 포함됩니다.
          </div>
          <!-- 미리보기 -->
          <div class="row items-center q-mt-md q-mb-sm">
            <div class="section-label">회차 미리보기</div>
            <q-space />
            <span v-if="preview.length" class="text-caption text-grey-6">
              생성 {{ newCount }} · 기존 {{ preview.length - newCount }}
            </span>
          </div>
          <q-list bordered separator class="rounded-borders">
            <q-item v-for="occ in preview" :key="occ.occurrenceDate">
              <q-item-section>
                <q-item-label>{{ occ.title }}</q-item-label>
                <q-item-label caption>{{ occ.occurrenceDate }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-badge v-if="occ.alreadyExists" color="grey-5" outline>이미 있음</q-badge>
                <q-badge v-else color="teal" outline>생성 예정</q-badge>
              </q-item-section>
            </q-item>
            <q-item v-if="!preview.length">
              <q-item-section class="text-grey-6 text-center q-py-sm">해당 월에 회차가 없습니다.</q-item-section>
            </q-item>
          </q-list>
        </q-card-section>

        <q-separator />
        <q-card-actions align="right" class="q-px-lg q-py-md">
          <q-btn flat label="닫기" color="grey-7" v-close-popup />
          <q-btn unelevated color="teal-7" :label="`생성 (${newCount})`"
            :loading="generating" :disable="!newCount" @click="doGenerate" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useQuasar } from 'quasar'
import type { QTableProps } from 'quasar'
import { getErrorMessage } from 'src/utils/http/error'
import { listProjects } from 'src/services/pm/project'
import type { Project } from 'src/services/pm/project'
import RecurringIssueFormDialog from './components/RecurringIssueFormDialog.vue'
import { rulePeriod, ruleSummary } from 'src/utils/pm/recurringRule'
import {
  listRecurringTemplates,
  deleteRecurringTemplate,
  previewOccurrences,
  generateOccurrences,
} from 'src/services/pm/recurringIssue'
import type { RecurringIssueTemplate, Occurrence } from 'src/services/pm/recurringIssue'

const $q = useQuasar()

const monthOptions = Array.from({ length: 12 }, (_, i) => ({ label: `${i + 1}월`, value: i + 1 }))
const loading = ref(false)
const rows = ref<RecurringIssueTemplate[]>([])
const projects = ref<Project[]>([])
const filterProjectId = ref<string | null>(null)

const columns: NonNullable<QTableProps['columns']> = [
  { name: 'name', label: '반복 업무', field: 'name', align: 'left' },
  { name: 'project', label: '프로젝트', field: 'projectId', align: 'left' },
  { name: 'rule', label: '반복 규칙', field: 'rule', align: 'left' },
  { name: 'state', label: '상태', field: 'active', align: 'left' },
  { name: 'actions', label: '', field: 'id', align: 'right' },
]

const projectOptions = computed(() => projects.value.map((p) => ({ label: `${p.key} · ${p.name}`, value: p.id })))
const filteredRows = computed(() => rows.value)

function projectName(id: string): string {
  const p = projects.value.find((x) => x.id === id)
  return p ? `${p.key} · ${p.name}` : '-'
}

async function load() {
  loading.value = true
  try {
    rows.value = await listRecurringTemplates(filterProjectId.value ?? undefined)
  } catch (e) {
    $q.notify({ type: 'negative', message: getErrorMessage(e, '목록 조회 실패') })
  } finally {
    loading.value = false
  }
}

const editor = ref<InstanceType<typeof RecurringIssueFormDialog>>()

function confirmDelete(row: RecurringIssueTemplate) {
  $q.dialog({
    title: '삭제 확인',
    message: `"${row.name}" 반복 업무를 삭제할까요? (이미 생성된 이슈는 그대로 유지됩니다)`,
    cancel: true,
    noBackdropDismiss: true, noRouteDismiss: true,
  }).onOk(() => {
    void doDelete(row.id)
  })
}

async function doDelete(id: string) {
  try {
    await deleteRecurringTemplate(id)
    $q.notify({ type: 'positive', message: '삭제되었습니다.' })
    await load()
  } catch (e) {
    $q.notify({ type: 'negative', message: getErrorMessage(e, '삭제 실패') })
  }
}

// ── 회차 생성 ──────────────────────────────────────────────
const genDialog = ref(false)
const genTarget = ref<RecurringIssueTemplate | null>(null)
const genYear = ref(new Date().getFullYear())
const genMonth = ref(new Date().getMonth() + 1)
const preview = ref<Occurrence[]>([])
const generating = ref(false)

const newCount = computed(() => preview.value.filter((o) => !o.alreadyExists).length)

function openGenerate(row: RecurringIssueTemplate) {
  genTarget.value = row
  genYear.value = new Date().getFullYear()
  genMonth.value = row.rule.freq === 'yearly' && row.rule.month
    ? row.rule.month : new Date().getMonth() + 1
  preview.value = []
  genDialog.value = true
  void loadPreview()
}

async function loadPreview() {
  if (!genTarget.value || !genYear.value || !genMonth.value) return
  try {
    preview.value = await previewOccurrences(genTarget.value.id, genYear.value, genMonth.value)
  } catch (e) {
    $q.notify({ type: 'negative', message: getErrorMessage(e, '미리보기 실패') })
  }
}

async function doGenerate() {
  if (!genTarget.value) return
  generating.value = true
  try {
    const res = await generateOccurrences(genTarget.value.id, genYear.value, genMonth.value)
    $q.notify({
      type: 'positive',
      message: `${res.created.length}건 생성, ${res.skipped.length}건 건너뜀`,
    })
    await loadPreview()
  } catch (e) {
    $q.notify({ type: 'negative', message: getErrorMessage(e, '생성 실패') })
  } finally {
    generating.value = false
  }
}

onMounted(async () => {
  try {
    projects.value = await listProjects()
  } catch { /* ignore */ }
  await load()
})
</script>

<style scoped>
.ri-dialog {
  width: 560px;
  max-width: 95vw;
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
</style>
