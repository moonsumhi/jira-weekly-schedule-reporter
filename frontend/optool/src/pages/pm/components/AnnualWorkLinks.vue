<template>
  <q-card v-if="!creating" class="link-picker">
    <q-card-section class="bo-dialog-heading">
      <div class="row items-center">
        <q-btn flat dense round icon="arrow_back" aria-label="상세로 돌아가기" class="q-mr-sm" :disable="!!saving" @click="cancel" />
        <h2 id="rule-picker-title" class="text-h6 q-ma-none">반복업무 연결</h2>
      </div>
      <p id="rule-picker-work">{{ work.year }}년 · {{ work.name }}</p>
    </q-card-section>

    <div v-if="loading" class="message" role="status">
      <q-spinner color="primary" size="24px" />
      반복 규칙을 불러오는 중입니다.
    </div>
    <div v-else-if="loadError" class="message" role="alert">
      <strong>반복 규칙을 불러오지 못했습니다</strong>
      <span>{{ loadError }}</span>
      <q-btn outline label="다시 시도" icon="refresh" @click="loadRules" />
    </div>
    <div v-else-if="!rules.length" class="message">
      <q-icon name="repeat" size="32px" />
      <template v-if="projects.length">
        <strong>등록된 반복업무가 없습니다</strong>
        <span>새 반복업무를 등록하면 이 연간 업무에 바로 연결됩니다.</span>
        <q-btn color="primary" icon="add" unelevated label="새 반복업무 등록" @click="create" />
      </template>
      <template v-else>
        <strong>접근 가능한 프로젝트가 없습니다</strong>
        <span>반복업무를 연결하려면 프로젝트 접근 권한이 필요합니다.</span>
      </template>
    </div>

    <template v-else>
      <q-card-section class="picker-tools">
        <q-input ref="search" v-model="term" outlined dense clearable maxlength="200" :readonly="!!saving"
          placeholder="규칙명, 이슈 제목, 프로젝트 검색" aria-label="반복 규칙 검색" :autofocus="!$q.platform.is.mobile">
          <template #prepend><q-icon name="search" /></template>
        </q-input>
        <div class="rule-counter row items-center justify-between">
          <strong aria-live="polite">{{ term?.trim() ? '검색 결과' : '반복 규칙' }} <b>{{ options.length }}개</b></strong>
          <q-btn v-if="projects.length" dense flat icon="add" :disable="!!saving" label="새 반복업무 등록" @click="create" />
        </div>
      </q-card-section>
      <div :key="term ?? ''" class="results scroll" :class="{ filtering: options.length < rules.length }"
        :style="{ '--count': Math.min(rules.length, 5) }">
        <ul v-if="options.length" aria-label="반복 규칙">
          <li v-for="item in options" :key="item.id">
            <div :id="'rule-' + item.id" class="rule">
              <strong>{{ item.name }}</strong>
              <span class="project">{{ item.project }}</span>
              <span class="schedule">{{ item.schedule }}</span>
              <span class="mode" :class="{ inactive: !item.active }">{{ item.mode }}</span>
            </div>
            <span v-if="item.owner?.id === work.id" class="linked"><q-icon name="check" />연결됨</span>
            <span v-else-if="item.owner" class="elsewhere" :title="item.owner.name">다른 업무에 연결됨</span>
            <q-btn v-else dense outline label="연결" class="connect" :aria-describedby="'rule-' + item.id"
              :loading="saving === item.id" :disable="!!saving" @click="link(item.id)" />
          </li>
        </ul>
        <div v-else class="message">
          <strong>일치하는 반복 규칙이 없습니다</strong>
          <q-btn flat label="검색어 지우기" @click="clearSearch" />
        </div>
      </div>
    </template>
    <p v-if="!loading && !loadError && (rules.length || projects.length)" class="notice">
      <q-icon name="info_outline" size="16px" />
      <span>이 규칙의 {{ work.year }}년 일정이 반영됩니다. 업무와 규칙이 활성 상태면 다음 해에도 자동 연결됩니다.</span>
    </p>
  </q-card>
  <RecurringIssueFormDialog ref="ruleForm" embedded :projects="projects" @cancel="creating = false" @saved="emit('changed')" />
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useQuasar, type QInput } from 'quasar'
import { listProjects, type Project } from 'src/services/pm/project'
import { listRecurringTemplates, type RecurringIssueTemplate } from 'src/services/pm/recurringIssue'
import { linkTemplate, type AnnualWork } from 'src/services/pm/annualWork'
import type { WorkRow } from 'src/utils/pm/annualWork'
import { rulePeriod, ruleSummary } from 'src/utils/pm/recurringRule'
import { getErrorMessage } from 'src/utils/http/error'
import RecurringIssueFormDialog from './RecurringIssueFormDialog.vue'

const props = defineProps<{ work: WorkRow; works: AnnualWork[] }>()
const emit = defineEmits<{ close: []; changed: [] }>()
const $q = useQuasar()
const creating = ref(false)
const ruleForm = ref<InstanceType<typeof RecurringIssueFormDialog>>()
const search = ref<QInput>()
const term = ref<string | null>('')
const projects = ref<Project[]>([])
const rules = ref<RecurringIssueTemplate[]>([])
const saving = ref<string | null>(null)
const loading = ref(false)
const loadError = ref('')

// 같은 연도에 다른 업무가 사용하는 규칙도 월별 필터와 무관하게 구분한다.
const entries = computed(() => {
  const owners = new Map<string, AnnualWork>()
  for (const row of props.works) {
    for (const template of row.templates) owners.set(template.id, row)
  }
  const byId = new Map(projects.value.map(p => [p.id, p]))
  return rules.value.map(t => {
    const project = byId.get(t.projectId)
    return {
      id: t.id, name: t.name, active: t.active, owner: owners.get(t.id),
      project: project ? `${project.name} (${project.key})` : '프로젝트 미확인',
      schedule: [rulePeriod(t.rule), ruleSummary(t.rule), t.rule.time].join(' '),
      mode: !t.active ? '비활성' : t.autoEnabled ? '자동 생성' : '수동 생성',
      keywords: [t.name, t.blueprint.title, project?.name, project?.key].join(' ').toLowerCase(),
    }
  })
})
const options = computed(() => {
  const query = term.value?.trim().toLowerCase()
  return query ? entries.value.filter(t => t.keywords.includes(query)) : entries.value
})
function clearSearch() {
  term.value = ''
  search.value?.focus()
}

onMounted(loadRules)
async function loadRules() {
  loading.value = true
  loadError.value = ''
  try {
    const [templates, available] = await Promise.all([listRecurringTemplates(undefined, true), listProjects()])
    rules.value = templates
    projects.value = available
  } catch (e) {
    loadError.value = getErrorMessage(e, '잠시 후 다시 시도해 주세요.')
  } finally { loading.value = false }
}
function cancel() {
  if (saving.value) return
  if (creating.value) ruleForm.value?.cancel()
  else emit('close')
}
function create() {
  creating.value = true
  ruleForm.value?.openCreate(props.work)
}
async function link(id: string) {
  if (saving.value) return
  saving.value = id
  try {
    await linkTemplate(props.work.id, id)
    emit('changed')
    $q.notify({ type: 'positive', message: '반복업무를 연결했습니다.' })
  } catch (e) {
    $q.notify({ type: 'negative', message: getErrorMessage(e, '반복 규칙을 확인해 주세요.') })
  } finally { saving.value = null }
}
defineExpose({ cancel })
</script>

<style scoped>
.link-picker {
  --gutter: 24px;
  --row-height: 72px;
  width: 640px;
  max-width: calc(100vw - 32px);
  display: flex;
  flex-direction: column;
  color: var(--bo-text);
  word-break: keep-all;
  overflow-wrap: anywhere;
}
.bo-dialog-heading, .picker-tools { flex: none; padding: 16px var(--gutter); }
.bo-dialog-heading h2 { font-weight: 700; letter-spacing: -0.4px; }
.bo-dialog-heading p {
  margin: 4px 0 0;
  max-height: 3.1em;
  overflow: auto;
  font-size: 14px;
  color: var(--bo-secondary);
}
.picker-tools { padding-bottom: 6px; }
.rule-counter { margin-top: 12px; gap: 4px; }
.picker-tools b, .picker-tools .q-btn, .connect { color: var(--bo-accent-ink); }
.picker-tools b { margin-left: 4px; font-variant-numeric: tabular-nums; }
.picker-tools .q-btn { margin-right: -8px; font-size: 13px; }
.results {
  max-height: calc(5 * var(--row-height));
  min-height: var(--row-height);
  padding-inline: var(--gutter);
  overscroll-behavior: contain;
}
/* 검색 결과가 줄어들어도 입력창의 위치를 유지한다. */
.results.filtering { height: calc(var(--count) * var(--row-height)); }
.results ul { margin: 0; padding: 0; list-style: none; }
.results li {
  display: flex;
  align-items: center;
  gap: 16px;
  min-height: var(--row-height);
  padding-block: 12px;
  border-top: 1px solid var(--bo-border);
}
.rule {
  display: grid;
  flex: 1;
  min-width: 0;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
  grid-template-areas: 'name schedule' 'project mode';
  gap: 3px 16px;
  align-items: center;
  color: var(--bo-muted);
  font-size: 13px;
}
.rule strong { grid-area: name; font-size: 15px; font-weight: 650; color: var(--bo-text); }
.project { grid-area: project; }
.schedule { grid-area: schedule; font-variant-numeric: tabular-nums; color: var(--bo-secondary); }
.mode { grid-area: mode; }
.inactive { color: var(--bo-warning); }
.connect, .linked, .elsewhere { width: 72px; flex: none; font-size: 13px; }
.results .connect { min-height: 34px; }
.connect:hover, .connect:focus-visible { background: var(--bo-accent-soft); }
.linked { display: inline-flex; align-items: center; justify-content: center; gap: 4px; color: var(--bo-success); font-weight: 600; }
.linked .q-icon { font-size: 17px; }
.elsewhere { color: var(--bo-muted); text-align: center; }
.message {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 36px var(--gutter);
  text-align: center;
  color: var(--bo-muted);
  font-size: 13px;
}
.message strong { color: var(--bo-text); font-size: 16px; }
.message > .q-icon { color: var(--bo-accent-ink); margin-bottom: 6px; }
.message .q-btn { margin-top: 12px; }
.results .message { min-height: 100%; gap: 2px; padding: 6px 0; }
.results .message strong { font-size: 14px; }
.results .message .q-btn { color: var(--bo-accent-ink); margin-top: 0; }
.notice {
  display: flex;
  gap: 8px;
  flex: none;
  margin: 0;
  padding: 14px var(--gutter);
  border-top: 1px solid var(--bo-border);
  background: var(--bo-surface-subtle);
  color: var(--bo-muted);
  font-size: 13px;
}
.notice .q-icon { margin-top: 2px; }
@media (max-width: 600px) {
  .link-picker { --gutter: 16px; --row-height: 96px; }
  .bo-dialog-heading { padding-block: 12px; }
  .rule-counter { margin-top: 8px; }
  .picker-tools strong { font-size: 13px; }
  .results li { gap: 8px; }
  .rule { display: flex; flex-wrap: wrap; gap: 2px 6px; }
  .rule strong, .project { flex-basis: 100%; }
  .mode, .project, .schedule { font-size: 12px; }
  .connect, .linked, .elsewhere { width: 64px; }
  .notice { font-size: 12px; padding-block: 12px; }
}
@media (pointer: coarse) {
  .results .connect, .picker-tools .q-btn { min-height: 44px; }
}
@media (max-height: 500px) {
  .link-picker { display: block; }
  .results, .results.filtering { max-height: none; height: auto; }
}
</style>
