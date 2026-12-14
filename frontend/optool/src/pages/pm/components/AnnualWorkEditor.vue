<template>
  <PmConfirmPanel v-if="deleting" title="연간 업무 삭제" action="삭제" :busy="busy"
    :message="`‘${original?.name}’을 연간 업무 목록에서 삭제합니다. 스케줄과 반복 규칙은 그대로 남습니다.`"
    @cancel="cancel" @confirm="finish(true)" />
  <q-card v-else class="work-editor">
    <q-form class="editor-form" @submit="save">
      <q-card-section class="bo-dialog-heading row items-center">
        <q-btn v-if="original" flat dense round icon="arrow_back" aria-label="상세로 돌아가기" class="q-mr-sm" :disable="busy" @click="cancel" />
        <h2 id="annual-editor-title" class="text-h6 q-ma-none">연간 업무 {{ original ? '수정' : '등록' }}</h2>
        <q-space />
        <q-btn v-if="!original" flat round dense icon="close" aria-label="닫기" :disable="busy" @click="cancel" />
        <p v-if="!original" class="editor-help full-width">정확한 날짜와 반복 주기는 등록 후에 정할 수 있습니다.</p>
      </q-card-section>
      <q-card-section class="fields scroll">
        <div class="full">
          <label for="annual-name">업무명 <span>*</span></label>
          <q-input for="annual-name" v-model="form.name" outlined dense autofocus maxlength="200"
            placeholder="예) SSL 인증서 갱신 작업" aria-required="true" hide-bottom-space :rules="[required]" />
        </div>
        <div>
          <label for="annual-year">연도 <span>*</span></label>
          <q-input for="annual-year" v-model.number="form.year" type="number" min="1901" max="9998" required
            outlined dense :readonly="!!original?.linked" suffix="년">
            <template v-if="original?.linked" #append>
              <q-icon name="lock_outline" size="16px"><q-tooltip>연결된 업무는 연도를 변경할 수 없습니다.</q-tooltip></q-icon>
            </template>
          </q-input>
        </div>
        <div>
          <label for="annual-category">업무 분류 <span>*</span></label>
          <q-select behavior="menu" for="annual-category" v-model="form.category" :options="categories" placeholder="선택 또는 직접 입력"
            outlined dense use-input fill-input hide-selected maxlength="80" hide-bottom-space aria-required="true"
            input-debounce="0" new-value-mode="add-unique" @input-value="categoryText = $event" @blur="useTypedCategory"
            :rules="[required]" />
        </div>
        <div class="full">
          <label for="annual-owner">관리 담당자 <span>*</span></label>
          <q-select behavior="menu" for="annual-owner" v-model="form.ownerId" :options="owners" outlined dense emit-value map-options
            use-input fill-input hide-selected input-debounce="0" @filter="filterOwners" aria-required="true" hide-bottom-space :rules="[required]">
            <template #prepend><q-icon name="person_outline" size="19px" /></template>
            <template #no-option><q-item><q-item-section>일치하는 담당자가 없습니다.</q-item-section></q-item></template>
          </q-select>
        </div>
        <div class="full" role="group" aria-labelledby="annual-months">
          <div class="months-header">
            <strong id="annual-months">계획 월</strong>
            <span>복수 선택</span>
            <q-space />
            <q-btn flat dense label="전체 선택" :disable="form.plannedMonths.length === 12"
              @click="form.plannedMonths = [...months]" />
            <q-btn flat dense label="선택 해제" :disable="!form.plannedMonths.length"
              @click="form.plannedMonths = []" />
          </div>
          <div class="months">
            <q-checkbox v-for="m in months" :key="m" v-model="form.plannedMonths" :val="m"
              :label="m + '월'" dense size="sm" color="primary" />
          </div>
        </div>
        <button v-if="!original" type="button" class="extra-toggle full" :aria-expanded="expanded"
          aria-controls="annual-extra" @click="expanded = !expanded">
          <strong>추가 항목</strong>
          <span>업무 설명 · 사용 여부</span>
          <q-icon :name="expanded ? 'expand_less' : 'expand_more'" size="20px" />
        </button>
        <div v-show="original || expanded" id="annual-extra" class="extra full">
          <div class="full">
            <label for="annual-description">업무 설명</label>
            <q-input for="annual-description" v-model="form.description" outlined dense type="textarea" rows="3" maxlength="5000"
              placeholder="업무 목적과 주요 내용을 입력하세요." />
          </div>
          <div class="full usage">
            <strong>사용 여부</strong>
            <q-toggle v-model="form.active" dense left-label :label="form.active ? '사용' : '미사용'" />
          </div>
        </div>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn v-if="original" flat color="negative" label="업무 삭제" :disable="busy" @click="deleting = true" />
        <q-space />
        <q-btn @click="cancel" flat label="취소" :disable="busy" />
        <q-btn type="submit" color="primary" unelevated :label="original ? '저장' : '업무 등록'" :loading="busy" />
      </q-card-actions>
    </q-form>
  </q-card>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import PmConfirmPanel from './PmConfirmPanel.vue'
import { useQuasar } from 'quasar'
import { useAuthStore } from 'stores/auth'
import { listPmUsers, type PmUser } from 'src/services/pm/users'
import { deleteWork, saveWork, type WorkFields } from 'src/services/pm/annualWork'
import type { WorkRow } from 'src/utils/pm/annualWork'
import { getErrorMessage } from 'src/utils/http/error'

const props = defineProps<{ original: WorkRow | undefined; year: number; month: number | null; categories: string[] }>()
const months = Array.from({ length: 12 }, (_, i) => i + 1)
const emit = defineEmits<{ close: []; saved: [year: number, id?: string] }>()
const $q = useQuasar()
const auth = useAuthStore()
const expanded = ref(false)
const deleting = ref(false)
const busy = ref(false)
const people = ref<PmUser[]>([])
const query = ref('')
const categoryText = ref(props.original?.category ?? '')
const categories = computed(() => [...new Set([...props.categories, '서비스 운영', '서비스 품질', '정보보안', '인프라'])])
const owners = computed(() => people.value.filter(p => [p.name, p.email, p.team].join(' ').toLowerCase().includes(query.value))
  .map(p => ({ value: p.id, label: [p.name || p.email, p.team].filter(Boolean).join(' · ') })))
const required = (v: string) => !!v?.trim() || '필수 항목입니다.'
function filterOwners(value: string, update: (fn: () => void) => void) {
  update(() => { query.value = value.trim().toLowerCase() })
}
function useTypedCategory() {
  if (categoryText.value.trim()) form.value.category = categoryText.value.trim()
}
function blank(): WorkFields {
  return { year: props.year, plannedMonths: props.month ? [props.month] : [], name: '', category: '', ownerId: String(auth.me?.id ?? ''), description: '', active: true }
}
const form = ref<WorkFields>(props.original ? { ...props.original, plannedMonths: [...props.original.plannedMonths] } : blank())
onMounted(async () => {
  try { people.value = await listPmUsers() }
  catch (e) { notifyError(e); emit('close') }
})
function cancel() {
  if (busy.value) return
  if (deleting.value) deleting.value = false
  else emit('close')
}
function notifyError(e: unknown) {
  $q.notify({ type: 'negative', message: getErrorMessage(e, '연간 업무를 처리하지 못했습니다.') })
}
async function finish(remove: boolean) {
  if (busy.value) return
  busy.value = true
  try {
    if (remove && props.original) {
      await deleteWork(props.original.id)
      emit('saved', props.year)
    } else {
      const id = await saveWork(props.original?.id, form.value)
      emit('saved', form.value.year, id)
    }
  } catch (e) {
    busy.value = false
    notifyError(e)
  }
}
function save() { void finish(false) }
defineExpose({ cancel })
</script>

<style scoped>
.work-editor { width: 560px; max-width: 94vw; color: var(--bo-text); }
.editor-form { display: flex; flex-direction: column; max-height: inherit; }
.bo-dialog-heading, .q-card__actions { flex: none; padding: 16px 24px; }
.bo-dialog-heading h2 { font-size: 19px; font-weight: 700; }
.editor-help { margin: 4px 0 0; font-size: 13px; color: var(--bo-muted); word-break: keep-all; }
.fields { display: grid; grid-template-columns: minmax(116px, 1fr) minmax(0, 2fr); gap: 18px 16px; padding: 20px 24px; min-height: 0; }
.months-header { display: flex; align-items: center; gap: 6px; margin-bottom: 6px; font-size: 13px; color: var(--bo-secondary); }
.months-header span { color: var(--bo-muted); font-size: 12px; }
.months-header .q-btn { padding-inline: 6px; font-size: 12px; color: var(--bo-accent-ink); }
.months { display: grid; grid-template-columns: repeat(6, 1fr); gap: 6px; }
.months .q-checkbox {
  min-height: 38px;
  justify-content: center;
  font-size: 13px;
  border: 1px solid var(--bo-border);
  border-radius: var(--bo-control-radius);
  color: var(--bo-secondary);
}
.months .q-checkbox[aria-checked="true"] {
  color: var(--bo-accent-ink);
  background: var(--bo-accent-soft);
  border-color: var(--bo-accent-ink);
  font-weight: 600;
}
.months .q-checkbox:focus-visible { outline: 2px solid var(--bo-accent-ink); outline-offset: 1px; }
.extra { display: grid; gap: 18px; }
.extra-toggle {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 0 0;
  min-height: 44px;
  font: inherit;
  font-size: 13px;
  text-align: left;
  color: var(--bo-secondary);
  background: none;
  border: 0;
  border-top: 1px solid var(--bo-border);
  cursor: pointer;
  word-break: keep-all;
}
.extra-toggle strong { flex: none; }
.extra-toggle span { font-size: 12px; color: var(--bo-muted); }
.extra-toggle .q-icon { margin-left: auto; }
.extra-toggle:hover, .extra-toggle:focus-visible { color: var(--bo-accent-ink); }
.full { grid-column: 1 / -1; min-width: 0; }
.fields label, .usage strong { display: block; font-size: 13px; line-height: 20px; font-weight: 600; color: var(--bo-secondary); }
.fields label { margin-bottom: 6px; }
.fields label span { color: var(--q-negative); }
.usage { display: flex; align-items: center; justify-content: space-between; }
.q-card__actions { border-top: 1px solid var(--bo-border); }
.q-card__actions .q-btn[type="submit"] { min-width: 84px; }
@media (max-width: 520px) {
  .months { grid-template-columns: repeat(4, 1fr); }
  .months .q-checkbox { min-height: 44px; }
  .bo-dialog-heading, .q-card__actions { padding: 12px 16px; }
  .fields { padding: 16px; gap: 16px 12px; }
  .q-card__actions .q-btn[type="submit"] { min-width: 64px; }
}
@media (max-width: 360px) {
  .months { grid-template-columns: repeat(3, 1fr); }
}
</style>
