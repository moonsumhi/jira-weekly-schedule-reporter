<template>
  <q-dialog
    v-model="visible"
    :persistent="busy"
    aria-labelledby="work-link-title"
    aria-describedby="work-link-sr"
    @hide="emit('close')"
  >
    <q-card class="work-link-dialog" :class="{ 'read-only': !editable }">
      <header class="dialog-heading">
        <div>
          <h2 id="work-link-title">{{ documentType }}{{ editable ? ' 연결' : '' }}</h2>
          <div id="work-link-sr" :title="target.title">{{ target.srNo }} · {{ target.title }}</div>
        </div>
        <q-btn flat round dense icon="close" aria-label="닫기" :disable="busy" @click="visible = false" />
      </header>
      <div class="dialog-content">
        <section v-if="linked.length" class="linked-list" aria-label="연결된 문서">
          <h3>
            연결된 문서 <b>{{ linked.length }}건</b>
          </h3>
          <div v-for="link in linked" :key="link.id" class="linked-row">
            <div class="doc-name">
              <button v-if="link.current" type="button" class="original" @click="open(link.current)">
                {{ link.title }}
              </button>
              <strong v-else>{{ link.title }}</strong>
              <span>{{
                [link.workDate, link.version + '판', ...link.assets].filter(Boolean).join(' · ')
              }}</span>
              <span v-if="!link.current" class="text-negative">원본 확인 불가</span>
              <span v-else-if="changed(link)"
                >원본 변경 ·
                {{
                  [
                    link.current.title,
                    link.current.version + '판',
                    link.current.workDate,
                    ...link.current.assets,
                  ]
                    .filter(Boolean)
                    .join(' · ')
                }}</span
              >
              <template v-if="kind === 'RESULT'">
                <q-select
                  v-if="editable && link.current && plans.length"
                  :model-value="matchingPlan(link, target.srId) || null"
                  dense
                  outlined
                  clearable
                  emit-value
                  map-options
                  label="대응 작업계획서 (선택)"
                  :options="plans"
                  option-value="id"
                  option-label="title"
                  :disable="busy"
                  @update:model-value="pair(link, $event)"
                />
                <span v-else-if="matchingPlan(link, target.srId)"
                  >대응 계획 ·
                  {{
                    plans.find((p) => p.id === matchingPlan(link, target.srId))?.title || '확인 불가'
                  }}</span
                >
              </template>
            </div>
            <q-btn
              v-if="editable"
              flat
              dense
              icon="link_off"
              label="해제"
              :aria-label="link.title + ' 연결 해제'"
              :disable="busy"
              @click="remove(link)"
            />
          </div>
        </section>
        <template v-if="editable">
          <div class="search-fields">
            <div>
              <label for="work-link-search">문서 검색</label>
              <q-input
                v-model="search"
                for="work-link-search"
                dense
                outlined
                clearable
                maxlength="200"
                placeholder="양식, 작업명 또는 작업일"
                :disable="busy"
                autocomplete="off"
              >
                <template #prepend><q-icon name="search" /></template>
              </q-input>
            </div>
            <div>
              <label for="work-link-asset">자산 검색</label>
              <q-input
                v-model="asset"
                for="work-link-asset"
                dense
                outlined
                clearable
                maxlength="200"
                placeholder="자산명 또는 IP 주소"
                :disable="busy"
                autocomplete="off"
              >
                <template #prepend><q-icon name="dns" /></template>
              </q-input>
            </div>
          </div>
          <div class="results-heading">
            <span aria-live="polite"
              >{{ loading ? '검색 중' : error ? '검색 오류' : '검색 결과' }}
              <b v-if="!loading && !error">{{ docs.length }}건</b>
            </span>
            <q-btn
              v-if="search || asset"
              dense
              flat
              icon="refresh"
              label="초기화"
              :disable="busy"
              @click="resetSearch"
            />
          </div>
          <div
            ref="list"
            class="scroll choices"
            :aria-busy="loading"
            role="radiogroup"
            :aria-label="documentType + ' 선택'"
          >
            <div v-if="error" class="feedback" role="alert">
              <p>{{ error }}</p>
              <q-btn flat dense color="primary" label="다시 시도" @click="refresh" />
            </div>
            <div v-else-if="loading && !docs.length" class="feedback">
              <q-spinner size="26px" aria-label="문서 불러오는 중" />
            </div>
            <div v-else-if="!docs.length" class="feedback">
              <q-icon name="search_off" size="32px" />
              <strong>{{
                search || asset ? '검색 결과가 없습니다' : '연결할 수 있는 ' + documentType + '가 없습니다'
              }}</strong>
              <span v-if="search || asset">검색어를 바꾸거나 조건을 초기화해 보세요.</span>
            </div>
            <template v-else>
              <div class="doc-grid titles" aria-hidden="true">
                <span>작업명 · 양식</span><span>작업일</span><span>연결 자산</span><span>원본</span>
              </div>
              <div v-for="w in docs" :key="w.id" class="doc-row" :class="{ selected: chosenId === w.id }">
                <label class="doc-grid doc-option">
                  <input
                    v-model="chosenId"
                    type="radio"
                    name="work-link-document"
                    :value="w.id"
                    :disabled="busy || loading"
                    :aria-label="w.title + ' ' + (w.workDate || '')"
                  />
                  <span class="doc-name">
                    <strong>{{ w.title }}</strong>
                    <span>{{ w.templateTitle }}</span>
                  </span>
                  <span class="doc-date" :title="w.workDate">{{
                    w.workDate?.slice(0, 10) || '일자 미정'
                  }}</span>
                  <span class="doc-assets" :title="w.assets.join(', ')">
                    {{ w.assets[0] || '—'
                    }}<template v-if="w.assets.length > 1"> 외 {{ w.assets.length - 1 }}건</template>
                  </span>
                </label>
                <q-btn
                  dense
                  flat
                  round
                  icon="visibility"
                  class="preview"
                  :aria-label="w.title + ' 원본 보기'"
                  @click="open(w)"
                >
                  <q-tooltip>원본 보기</q-tooltip>
                </q-btn>
              </div>
              <p v-if="results.length === 30" class="limit">
                최근 30건까지 표시합니다. 검색어로 범위를 좁힐 수 있습니다.
              </p>
            </template>
          </div>
        </template>
        <div v-else-if="!linked.length" class="feedback">연결된 문서가 없습니다.</div>
      </div>
      <footer>
        <template v-if="editable">
          <q-select
            v-if="kind === 'RESULT' && plans.length && chosen"
            v-model="plan"
            class="related-plan"
            dense
            outlined
            clearable
            emit-value
            map-options
            label="대응 작업계획서 (선택)"
            :options="plans"
            option-value="id"
            option-label="title"
            :disable="busy"
          />
          <span v-else-if="chosen && !loading" class="picked-name"
            ><q-icon name="check" size="17px" />{{ chosen.title }}</span
          >
          <q-space />
          <q-btn flat label="취소" :disable="busy" @click="visible = false" />
          <q-btn
            unelevated
            color="primary"
            label="연결"
            :loading="busy"
            :disable="loading || !chosen"
            @click="submit"
          />
        </template>
        <q-btn v-else flat label="닫기" @click="visible = false" />
      </footer>
    </q-card>
  </q-dialog>
  <WorkDocumentEntryDialog
    v-if="preview && previewOpen"
    v-model="previewOpen"
    :entry-id="preview.id"
    :title="preview.templateTitle"
    back-label="문서 연결로 돌아가기"
    @saved="refresh"
  />
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useQuasar } from 'quasar';
import { api } from 'src/boot/axios';
import WorkDocumentEntryDialog from 'src/components/WorkDocumentEntryDialog.vue';
import {
  deploymentError,
  matchingPlan,
  workLabels,
  srDeploymentApi,
  type Kind,
  type Save,
  type Target,
  type Work,
  type WorkLink,
} from 'src/services/srDeployments';

const props = defineProps<{
  target: Target;
  kind: Kind;
  linked: WorkLink[];
  plans: WorkLink[];
  editable: boolean;
  busy: boolean;
  save: Save;
}>();
const emit = defineEmits<{ close: []; reload: [] }>();
const q = useQuasar();
const visible = ref(true);
const preview = ref<Work>();
const previewOpen = ref(false);
const documentType = computed(() => workLabels[props.kind]);
const list = ref<HTMLElement>();
const search = ref<string | null>('');
const asset = ref<string | null>('');
const results = ref<Work[]>([]);
const loading = ref(false);
const error = ref('');
const revision = ref(0);
const chosenId = ref('');
const docs = computed(() => results.value.filter((w) => !props.linked.some((l) => l.id === w.id)));
const chosen = computed(() => docs.value.find((w) => w.id === chosenId.value));
const plan = ref<string | null>(null);

function changed(l: WorkLink) {
  return (
    l.current &&
    (l.version !== l.current.version ||
      l.title !== l.current.title ||
      l.workDate !== l.current.workDate ||
      l.assets.join() !== l.current.assets.join())
  );
}
function open(w: Work) {
  preview.value = w;
  previewOpen.value = true;
}
function resetSearch() {
  search.value = '';
  asset.value = '';
}
function refresh() {
  emit('reload');
  revision.value++;
}
watch(
  [search, asset, revision, () => props.editable],
  ([text, assetName, rev], previous, onCleanup) => {
    if (!props.editable) return;
    const typing = previous.length > 0 && previous[2] === rev;
    const controller = new AbortController();
    error.value = '';
    loading.value = true;
    if (typing) {
      chosenId.value = '';
      if (list.value) list.value.scrollTop = 0;
    }
    const timer = window.setTimeout(
      () => {
        void api
          .get<Work[]>(srDeploymentApi + '/documents', {
            params: { kind: props.kind, search: text?.trim() || '', asset: assetName?.trim() || '' },
            signal: controller.signal,
          })
          .then(({ data }) => {
            if (controller.signal.aborted) return;
            results.value = data;
            if (!chosen.value) {
              chosenId.value = '';
            }
          })
          .catch((e) => {
            if (controller.signal.aborted) return;
            results.value = [];
            error.value = deploymentError(e);
          })
          .finally(() => {
            if (!controller.signal.aborted) loading.value = false;
          });
      },
      typing ? 250 : 0,
    );
    onCleanup(() => {
      window.clearTimeout(timer);
      controller.abort();
    });
  },
  { immediate: true },
);

function saveLink(id: string, planId: string, remove = false) {
  return props.save(
    'links',
    {
      entry_id: id,
      kind: props.kind,
      sr_ids: [props.target.srId],
      plan_id: planId,
      remove,
    },
    'put',
  );
}
async function submit() {
  if (!props.editable || loading.value || !chosen.value) return;
  if (await saveLink(chosen.value.id, plan.value || '')) visible.value = false;
}
function pair(link: WorkLink, planId: string | null) {
  void saveLink(link.id, planId || '');
}
function remove(link: WorkLink) {
  q.dialog({
    title: documentType.value + ' 연결 해제',
    message:
      props.target.srNo + '에서 ‘' + link.title + '’ 연결을 해제할까요? 원본과 다른 SR의 연결은 유지됩니다.',
    ok: { label: '해제', color: 'negative', flat: true },
    cancel: { label: '취소', flat: true },
  }).onOk(() => {
    void saveLink(link.id, '', true);
  });
}
</script>

<style scoped lang="scss">
.work-link-dialog.q-card {
  --edge: 24px;
  --columns: minmax(0, 1fr) 115px 130px;
  width: 780px;
  max-width: calc(100vw - 32px);
  height: min(756px, calc(100dvh - 56px));
  max-height: calc(100dvh - 32px);
  display: flex;
  flex-direction: column;
  background: var(--bo-surface);
  color: var(--bo-text);
  font-size: 14px;
  line-height: 1.5;
  overflow: hidden;
  overflow-wrap: anywhere;
}
.work-link-dialog.q-card.read-only {
  height: auto;
  max-height: min(720px, calc(100dvh - 48px));
}
.read-only .dialog-content {
  flex: 0 1 auto;
}
.dialog-heading,
footer,
.results-heading,
.linked-row,
.doc-row {
  display: flex;
  align-items: center;
}
.dialog-heading,
footer {
  flex: none;
  justify-content: space-between;
  padding: 16px var(--edge);
  gap: 8px;
}
.dialog-heading {
  border-bottom: 1px solid var(--bo-border);
}
.dialog-heading > div {
  min-width: 0;
}
h2,
h3,
p {
  margin: 0;
}
h2 {
  font-size: 19px;
  font-weight: 700;
  line-height: 1.45;
  letter-spacing: -0.45px;
}
#work-link-sr {
  margin-top: 4px;
  font-size: 13px;
  color: var(--bo-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.linked-list {
  flex: none;
  padding: 12px var(--edge) 0;
  border-bottom: 1px solid var(--bo-border);
  background: var(--bo-surface-subtle);
}
.work-link-dialog:not(.read-only) .linked-list {
  overflow: auto;
  max-height: 164px;
}
.linked-list h3 {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
  letter-spacing: 0;
}
.linked-row {
  padding-block: 10px;
  gap: 12px;
}
.linked-row + .linked-row {
  border-top: 1px solid var(--bo-border);
}
.linked-row .q-select {
  margin-top: 4px;
  max-width: 380px;
}
.original {
  text-align: left;
  align-self: flex-start;
  background: none;
  border: 0;
  padding: 0;
  color: var(--q-primary);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
.original:hover {
  text-decoration: underline;
}
.linked-row .q-btn {
  font-size: 12px;
  flex: none;
}
.dialog-heading .q-btn,
.preview,
.linked-row .q-btn {
  color: var(--bo-muted);
}
.dialog-content {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  overflow: auto;
}
.search-fields {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  gap: 16px;
  padding: 20px var(--edge) 0;
}
.search-fields > div {
  min-width: 0;
}
.search-fields label {
  display: block;
  font-weight: 600;
  color: var(--bo-secondary);
  font-size: 13px;
  margin-bottom: 6px;
  cursor: pointer;
}
.work-link-dialog :deep(.q-field__prepend) {
  padding-right: 8px;
  color: var(--bo-muted);
}
.work-link-dialog :deep(.q-field__native) {
  min-width: 0;
}
.results-heading {
  min-height: 52px;
  justify-content: space-between;
  padding: 0 var(--edge);
  font-size: 13px;
  font-weight: 600;
}
.results-heading b,
.linked-list b {
  color: var(--q-primary);
  margin-left: 3px;
}
.results-heading .q-btn {
  font-size: 12px;
  color: var(--bo-muted);
}
.choices {
  flex: 1 0 130px;
  min-height: 0;
  border-top: 1px solid var(--bo-border);
  overscroll-behavior: contain;
}
.doc-grid {
  display: grid;
  grid-template-columns: var(--columns);
  align-items: center;
  gap: 16px;
}
.titles {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--bo-surface-subtle);
  font-size: 12px;
  color: var(--bo-muted);
  font-weight: 600;
  grid-template-columns: var(--columns) 34px;
  padding: 9px var(--edge) 9px calc(var(--edge) + 30px);
  border-bottom: 1px solid var(--bo-border);
}
.titles span:last-child {
  text-align: center;
}
.doc-row {
  padding: 0 var(--edge);
  gap: 16px;
  border-bottom: 1px solid var(--bo-border);
}
.doc-row:has(.doc-option:hover) {
  background: var(--bo-surface-subtle);
}
.doc-row.selected {
  background: var(--bo-accent-soft);
}
.doc-row:focus-within {
  box-shadow: inset 3px 0 var(--q-primary);
}
.doc-option {
  flex: 1;
  min-width: 0;
  padding: 12px 0;
  grid-template-columns: 14px var(--columns);
  cursor: pointer;
}
input[type='radio'] {
  width: 16px;
  height: 16px;
  flex: none;
  margin: 0;
  accent-color: var(--q-primary);
  cursor: pointer;
}
input:disabled {
  cursor: default;
}
.doc-name {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 2px;
  flex: 1;
}
.doc-name strong {
  font-weight: 600;
  letter-spacing: -0.15px;
}
.doc-name > span,
.limit {
  font-size: 12px;
  color: var(--bo-muted);
}
.doc-assets,
.doc-date {
  font-size: 13px;
  color: var(--bo-secondary);
}
.doc-date {
  font-variant-numeric: tabular-nums;
}
.doc-assets,
.picked-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.preview {
  width: 34px;
  height: 34px;
}
.preview :deep(.q-icon) {
  font-size: 19px;
}
.feedback {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 100%;
  min-height: 124px;
  color: var(--bo-muted);
  text-align: center;
  padding: 16px;
  font-size: 13px;
}
.feedback strong {
  color: var(--bo-secondary);
  font-size: 15px;
}
.limit {
  padding: 12px;
  text-align: center;
}
.related-plan {
  width: min(65%, 380px);
  min-width: 0;
}
footer {
  justify-content: flex-end;
  border-top: 1px solid var(--bo-border);
  padding-block: 14px;
}
footer .q-btn {
  flex: none;
  white-space: nowrap;
}
footer .q-btn--flat {
  color: var(--bo-secondary);
}
.picked-name {
  color: var(--bo-secondary);
  font-size: 13px;
}
.picked-name .q-icon {
  color: var(--q-primary);
  margin-right: 6px;
}
@media (max-width: 700px) {
  .work-link-dialog.q-card {
    --edge: 16px;
    height: min(720px, calc(100dvh - 32px));
  }
  .dialog-heading,
  footer {
    padding-block: 12px;
  }
  h2 {
    font-size: 17px;
  }
  .doc-grid.titles {
    display: none;
  }
  .doc-option {
    grid-template-columns: 16px auto minmax(0, 1fr);
    gap: 3px 10px;
  }
  .doc-option input {
    grid-row: 1/3;
  }
  .doc-option .doc-name {
    grid-column: 2/-1;
  }
  .doc-assets,
  .doc-date {
    font-size: 12px;
    color: var(--bo-muted);
  }
  .doc-row {
    gap: 8px;
  }
  .search-fields {
    padding-top: 14px;
    gap: 12px;
    grid-template-columns: 1fr 1fr;
  }
  .results-heading {
    min-height: 44px;
  }
  .picked-name {
    display: none;
  }
  footer {
    gap: 4px;
  }
  footer .q-btn {
    font-size: 13px;
    padding-inline: 10px;
  }
}
@media (max-width: 540px) {
  .search-fields {
    grid-template-columns: 1fr;
  }
  footer:has(.related-plan) {
    flex-wrap: wrap;
    row-gap: 10px;
  }
  .related-plan {
    width: 100%;
  }
}
@media (max-height: 520px) {
  .dialog-content {
    display: block;
  }

  .choices {
    overflow: visible;
  }
  .feedback {
    height: auto;
  }
  .titles {
    position: static;
  }
}
</style>
