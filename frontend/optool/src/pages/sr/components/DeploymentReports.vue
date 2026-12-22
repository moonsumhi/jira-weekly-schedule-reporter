<template>
  <template v-if="current">
    <div
      ref="toolbar"
      class="release-toolbar report-tools"
      :class="{ 'preview-toolbar': !(editable && editing) }"
    >
      <div class="report-header">
        <q-select
          :model-value="edition"
          :disable="uploading"
          dense
          outlined
          aria-label="판본"
          emit-value
          map-options
          :options="
            reports.map((r) => ({
              label: r.edition + '판 · ' + (r.final ? '확정' : '초안'),
              value: r.edition,
            }))
          "
          @update:model-value="selectEdition"
        />
        <span
          v-if="editable"
          class="edit-guide"
          :class="{ pending: dirty, uploading }"
          role="status"
        >
          <q-icon :name="dirty ? 'edit' : 'edit_document'" size="16px" />
          {{
            uploading
              ? '이미지 업로드 중…'
              : dirty
                ? '저장하지 않은 변경 사항'
                : '문서를 클릭해 바로 수정할 수 있습니다.'
          }}
        </span>
        <q-space />
        <q-btn
          v-if="editable"
          flat
          icon="edit_note"
          :label="editing ? '편집 닫기' : '내용 편집'"
          :disable="uploading"
          :aria-expanded="editing"
          @click="toggleEditor"
        />
      </div>
      <div class="report-files">
        <q-btn
          v-for="file in downloadFormats"
          :key="file.extension"
          flat
          :icon="file.icon"
          :label="file.label + ' 저장'"
          :disable="busy || dirty || !!downloading"
          :loading="downloading === file.extension"
          @click="download(file)"
        />
        <q-btn
          flat
          icon="print"
          label="인쇄·PDF 저장"
          :disable="dirty || uploading"
          @click="print"
        />
      </div>
      <q-btn
        v-if="allowed && latest?.final && manager"
        outline
        label="개정판 만들기"
        @click="revise"
      />
      <div v-if="editable" class="report-actions">
        <q-btn
          v-if="!current.stale"
          flat
          round
          dense
          icon="sync"
          aria-label="최신 내용 불러오기"
          :disable="busy"
          @click="change('refresh')"
          ><q-tooltip>최신 내용 불러오기</q-tooltip></q-btn
        >
        <q-btn
          outline
          label="저장"
          :loading="props.busy"
          :disable="uploading"
          @click="change('save')"
        >
          <q-tooltip>저장 (Ctrl / ⌘ + S)</q-tooltip>
        </q-btn>
        <q-btn
          v-if="manager"
          unelevated
          color="primary"
          label="확정"
          :disable="busy || current.stale || conflict"
          @click="confirm"
        />
      </div>
    </div>
    <q-banner v-if="conflict" rounded role="alert" class="bg-orange-1 text-brown-10">
      다른 사용자가 수정했습니다. 현재 입력과 저장된 값을 비교해 주세요.
      <div
        v-for="field in allFields.filter(
          (f) => (notes[f.key] || '') !== (current?.notes[f.key] || ''),
        )"
        :key="field.key"
        class="wrap"
      >
        저장된 {{ field.title }} · {{ current.notes[field.key] || field.original || '비어 있음' }}
      </div>
      <div v-for="field in allFields.filter((f) => f.imagesChanged)" :key="field.key + '-photos'">
        {{ field.editorLabel }} · 저장된 이미지 제외 {{ field.savedExcluded.length }}장
      </div>
      <template #action>
        <q-btn flat label="저장된 값 사용" :disable="uploading" @click="reset" />
        <q-btn v-if="editable" flat label="내 입력 유지" @click="conflict = false" />
      </template>
    </q-banner>
    <q-banner v-if="current.stale" rounded class="report-update bg-orange-1 text-brown-10">
      <div class="update-heading">
        <div class="update-message">
          <strong>자료가 변경되었습니다.</strong>
          <span v-if="current.final">결과서를 작성하려면 계획서를 개정하고 다시 확정해 주세요.</span>
          <span v-else-if="editable">최신 내용을 불러와도 직접 작성한 내용은 유지됩니다.</span>
        </div>
        <q-btn
          v-if="editable"
          outline
          icon="sync"
          label="최신 내용 불러오기"
          :disable="busy"
          @click="change('refresh')"
        />
      </div>
      <ul class="change-list" aria-label="변경 내역">
        <li v-for="change in changes" :key="change">{{ change }}</li>
      </ul>
    </q-banner>
    <DeploymentReportEditor
      v-if="editable && editing"
      v-model:selection="selection"
      :fields="fields"
      :notes="notes"
      :saved="current.notes"
      :busy="busy"
      @update="updateNote"
      @workers="chooseWorkers"
      @keydown.capture="saveShortcut"
    />
    <div class="report-layout" @keydown="saveShortcut">
      <DeploymentReportSheet
        :key="current.edition"
        :report="current"
        :draft="inlineDraft"
        :edit-schedule="!!editable && round.canControl && !busy"
        @schedule="emit('schedule')"
      />
    </div>
    <DeploymentImageSize v-if="editable && sizing" :target="sizing" @close="sizing = null" />
    <DeploymentWorkerPicker
      v-if="editable && workerTarget"
      :title="workerTarget.title"
      :ids="workerTarget.ids"
      :text="workerTarget.text"
      @apply="setWorkers"
      @close="workerTarget = null"
    />
    <Teleport to="body">
      <div class="deployment-print">
        <DeploymentReportSheet :report="current" />
      </div>
    </Teleport>
  </template>
  <div v-else class="empty">
    <q-icon name="description" size="34px" />
    <b>{{ labels[kind] }} 작성 전</b>
    <p v-if="allowed">
      {{
        kind === 'PLAN'
          ? '회차 일정과 대상 SR, 연결된 작업계획서로 초안을 만듭니다.'
          : round.phase === 'PLANNED'
            ? '초안을 만들면 확정된 계획을 기준으로 결과를 작성합니다. 이후에는 계획서를 개정할 수 없습니다.'
            : '확정한 계획과 연결된 작업결과서로 초안을 만듭니다.'
      }}
    </p>
    <p v-else-if="kind === 'RESULT' && ['DRAFT', 'PLANNED'].includes(round.phase)">
      최신 배포계획서를 확정하면 결과서를 작성할 수 있습니다.
    </p>
    <q-btn
      v-if="allowed"
      color="primary"
      unelevated
      :loading="busy"
      :label="labels[kind] + ' 초안 만들기'"
      @click="draft('')"
    />
    <q-btn v-else flat color="primary" label="배포 대상 확인" @click="emit('items')" />
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, provide, ref, watch, watchEffect } from 'vue';
import { exportFile, useQuasar } from 'quasar';
import { api } from 'src/boot/axios';
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router';
import {
  labels,
  srDeploymentApi,
  visibleTargets,
  type Kind,
  type Detail,
  type Save,
} from 'src/services/srDeployments';
import DeploymentReportEditor from './DeploymentReportEditor.vue';
import { reportFields, type ReportDraft, type WorkerChoice } from './deploymentReportFields';
import DeploymentWorkerPicker from './DeploymentWorkerPicker.vue';
import DeploymentReportSheet from './DeploymentReportSheet.vue';
import DeploymentImageSize from './DeploymentImageSize.vue';
import { planImagesKey, usePlanImages } from './deploymentPlanImages';
const props = defineProps<{
  kind: Kind;
  round: Detail;
  manager: boolean;
  write: boolean;
  busy: boolean;
  save: Save;
  edition: number;
}>();
const emit = defineEmits<{ items: []; schedule: [] }>();
const images = usePlanImages();
provide(planImagesKey, images);
const { uploading, sizing, imageChanges } = images;
const busy = computed(() => props.busy || uploading.value);
const route = useRoute(),
  router = useRouter(),
  q = useQuasar();
const reports = computed(() =>
  props.round.reports
    .filter((r) => r.kind === props.kind)
    .map((report) => ({
      ...report,
      // The API's camel-case transform capitalizes letters after digits in SR IDs.
      notes: Object.fromEntries(
        Object.entries(report.notes).map(([key, value]) => [key.toLowerCase(), value]),
      ),
      workerIds: Object.fromEntries(
        Object.entries(report.workerIds || {}).map(([key, value]) => [key.toLowerCase(), value]),
      ),
      excludedImages: Object.fromEntries(
        Object.entries(report.excludedImages || {}).map(([key, value]) => [key.toLowerCase(), value]),
      ),
    })),
);
const latest = computed(() => reports.value.at(-1));
const edition = ref(props.edition || latest.value?.edition);
const current = computed(
  () => reports.value.find((r) => r.edition === edition.value) || latest.value,
);
const allowed = computed(
  () =>
    props.write &&
    !props.round.completionPending &&
    (props.kind === 'PLAN'
      ? ['DRAFT', 'PLANNED'].includes(props.round.phase)
      : props.round.canRecordResults || (props.round.phase === 'CLOSED' && props.manager)),
);
const editable = computed(() => allowed.value && current.value && !current.value.final);
const notes = ref<Record<string, string>>({}),
  conflict = ref(false);
const editing = ref(false);
const toolbar = ref<HTMLElement>();
async function toggleEditor() {
  editing.value = !editing.value;
  if (editing.value) {
    await nextTick();
    toolbar.value?.scrollIntoView({ block: 'nearest' });
  }
}
const downloadFormats = [
  { extension: 'hwpx', label: '한글', icon: 'download' },
  { extension: 'md', label: 'MD', icon: 'description' },
] as const;
type DownloadFormat = (typeof downloadFormats)[number];
const downloading = ref<DownloadFormat['extension'] | null>(null);
const selection = ref('');
const workerChanges = ref<Record<string, string[] | null>>({});
const workerTarget = ref<{
  keys: string[];
  title: string;
  text: string;
  ids: string[] | undefined;
} | null>(null);
const fields = computed(() =>
  current.value
    ? reportFields(current.value, notes.value, imageChanges.value)
    : { overview: [], services: [], plan: false },
);
const allFields = computed(() => [
  ...fields.value.overview,
  ...fields.value.services.flatMap(({ label, name, members, fields }) =>
    fields.map((f) => ({ ...f, title: (members.length > 1 ? name : label) + ' · ' + f.title })),
  ),
]);
const inlineDraft = computed<ReportDraft | undefined>(() => {
  if (!editable.value || !current.value) return undefined;
  const inlineFields = Object.fromEntries(allFields.value.map((f) => [f.key, f]));
  for (const { sharedWorkers, name } of fields.value.services) {
    if (sharedWorkers) {
      inlineFields[sharedWorkers.key] = {
        ...sharedWorkers,
        title: `${name} · 작업자 (SR ${sharedWorkers.keys.length}건 공통)`,
      };
    }
  }
  return {
    fields: inlineFields,
    notes: notes.value,
    saved: current.value.notes,
    busy: props.busy,
    update: updateNote,
    chooseWorkers,
  };
});
const dirty = computed(
  () =>
    editable.value &&
    (Object.keys(workerChanges.value).length > 0 ||
      Object.keys(imageChanges.value).length > 0 ||
      allFields.value.some(
        (f) => (notes.value[f.key] || '') !== (current.value?.notes[f.key] || ''),
      )),
);
watch(
  () => dirty.value || uploading.value,
  (pending, _, onCleanup) => {
    if (!pending) return;
    const preventLoss = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener('beforeunload', preventLoss);
    onCleanup(() => window.removeEventListener('beforeunload', preventLoss));
  },
);
function chooseWorkers(key: string) {
  if (busy.value || !editable.value) return;
  const field = inlineDraft.value?.fields[key];
  if (!field) return;
  const shared = fields.value.services.find((s) => s.sharedWorkers?.key === key)?.sharedWorkers;
  const keys = shared?.keys ?? [key];
  const selections = keys.map((k) =>
    k in workerChanges.value ? workerChanges.value[k] : current.value?.workerIds[k],
  );
  workerTarget.value = {
    keys,
    title: field.title,
    text: notes.value[key] || field.original,
    ids: selections.every((ids) => ids != null) ? [...new Set(selections.flat())] : undefined,
  };
}
function setWorkers(users: WorkerChoice[]) {
  if (!workerTarget.value) return;
  const target = workerTarget.value;
  const ids = users.map((user) => user.id);
  const text = users.map((user) => user.label).join('\n') || '—';
  // 공통 칸을 열어 확인만 했을 때 SR별로 다른 기존 선택을 덮어쓰지 않는다.
  if (
    target.keys.length > 1 &&
    text === target.text &&
    (!target.ids || JSON.stringify(ids) === JSON.stringify(target.ids))
  ) {
    return;
  }
  for (const key of target.keys) {
    notes.value[key] = text;
    if (
      text === current.value?.notes[key] &&
      JSON.stringify(ids) === JSON.stringify(current.value.workerIds[key])
    ) {
      delete workerChanges.value[key];
    } else workerChanges.value[key] = ids;
  }
}
function updateNote(key: string, value: string) {
  if (key.startsWith('workers') && !value) {
    if (current.value?.notes[key]) workerChanges.value[key] = null;
    else delete workerChanges.value[key];
  }
  // A saved override must be cleared explicitly. Never submit untouched auto-filled values.
  if (!value && !(key in (current.value?.notes || {}))) delete notes.value[key];
  else notes.value[key] = value;
}
function saveShortcut(event: KeyboardEvent) {
  if (
    !editable.value ||
    event.isComposing ||
    !(event.ctrlKey || event.metaKey) ||
    event.code !== 'KeyS'
  )
    return;
  event.preventDefault();
  // Toast UI binds the same shortcut to strikethrough in both editing modes.
  event.stopPropagation();
  if (dirty.value && !busy.value) void change('save');
}
watch(
  current,
  (report, old) => {
    if (report?.edition !== old?.edition) {
      selection.value = '';
      editing.value = false;
    } else if (!fields.value.services.some((s) => s.scope === selection.value))
      selection.value = '';
  },
  { immediate: true },
);
const changes = computed(() => {
  const snap = current.value?.snapshot,
    r = props.round;
  if (!snap) return [];
  const list = visibleTargets(r).filter((i) => props.kind === 'RESULT' || !i.blocked);
  const delta: string[] = [];
  const actual = props.kind === 'RESULT' && r.actualStart;
  if (snap.start !== (actual ? r.actualStart : r.start) || snap.end !== (actual ? r.actualEnd : r.end))
    delta.push('일정 변경');
  for (const [n, t] of list.entries()) {
    const old = snap.items.find((i) => i.srId === t.srId);
    if (!old) delta.push(t.srNo + ' 추가');
    else if (
      old !== snap.items[n] ||
      old.title !== t.title ||
      old.assignee !== t.assignee ||
      old.scheduled !== t.scheduled ||
      old.documentNote !== t.documentNote ||
      JSON.stringify(old.result || null) !== JSON.stringify(t.result || null)
    )
      delta.push(t.srNo + ' 변경');
  }
  for (const t of snap.items)
    if (!list.some((i) => i.srId === t.srId)) delta.push(t.srNo + ' 제외');
  const links = r.links.filter((l) => l.kind === props.kind);
  if (
    links.length !== snap.links.length ||
    links.some(
      (l) =>
        !snap.links.some(
          (s) =>
            s.id === l.id &&
            l.current?.version === s.version &&
            s.srIds.join() === l.srIds.join() &&
            s.planId === l.planId &&
            JSON.stringify(s.planPairs) === JSON.stringify(l.planPairs),
        ),
    )
  )
    delta.push('연결된 작업 문서 변경');
  return delta.length ? delta : ['작업 문서 또는 SR 정보 변경'];
});
function canLeave() {
  if (uploading.value) {
    q.notify({ type: 'info', message: '이미지를 올린 뒤 이동해 주세요.' });
    return false;
  }
  if (!dirty.value) return true;
  return new Promise<boolean>((resolve) => {
    q.dialog({
      title: '저장하지 않은 변경 사항',
      message: '이동하면 작성한 내용이 사라집니다.',
      ok: { label: '저장하지 않고 이동', color: 'negative', flat: true },
      cancel: { label: '계속 작성', flat: true },
    })
      .onOk(() => resolve(true))
      .onDismiss(() => resolve(false));
  });
}
defineExpose({ canLeave });
onBeforeRouteLeave(() => canLeave());
onBeforeRouteUpdate((to, from) =>
  to.params.roundId !== from.params.roundId || to.query.month !== from.query.month
    ? canLeave()
    : true,
);
async function selectEdition(value: number) {
  if (value === edition.value || !(await canLeave())) return;
  edition.value = value;
  remember();
}
function remember() {
  void router.replace({ query: { ...route.query, edition: edition.value } });
}
function reset() {
  notes.value = { ...current.value?.notes };
  workerChanges.value = {};
  imageChanges.value = {};
  workerTarget.value = null;
  conflict.value = false;
}
let saving = false;
watch(
  current,
  (v, old) => {
    if (
      !saving &&
      old &&
      !old.final &&
      v?.edition === old.edition &&
      (Object.keys(workerChanges.value).length ||
        Object.keys(imageChanges.value).length ||
        JSON.stringify(notes.value) !== JSON.stringify(old.notes))
    ) {
      if (v.final) reset();
      else if (
        JSON.stringify(v.notes) !== JSON.stringify(old.notes) ||
        JSON.stringify(v.workerIds) !== JSON.stringify(old.workerIds) ||
        JSON.stringify(v.excludedImages) !== JSON.stringify(old.excludedImages)
      )
        conflict.value = true;
    } else reset();
  },
  { immediate: true },
);
async function draft(reason: string) {
  if (await props.save('reports', { kind: props.kind, action: 'draft', reason })) {
    edition.value = latest.value?.edition;
    remember();
  }
}
function revise() {
  q.dialog({
    title: '새 판 만들기',
    message: '이전 확정본은 보존됩니다.',
    prompt: { model: '', label: '개정 사유', isValid: (s) => !!s.trim() },
    cancel: true,
  }).onOk((reason: string) => {
    void draft(reason);
  });
}
async function change(action: string) {
  if (busy.value) return;
  const tooLong = allFields.value.find((f) => (notes.value[f.key]?.length || 0) > 5000);
  if (tooLong) {
    q.notify({ message: tooLong.title + ' · 5,000자 이내로 입력해 주세요.', type: 'warning' });
    return;
  }
  if (conflict.value) {
    q.notify({ message: '저장된 값과 입력을 먼저 비교해 주세요.', type: 'warning' });
    return;
  }
  const input = { ...notes.value };
  const changes = { ...workerChanges.value };
  const excluded = { ...imageChanges.value };
  const text = Object.fromEntries(
    Object.entries(input).filter(([key]) => !key.startsWith('workers')),
  );
  const version = props.round.version;
  saving = true;
  const ok = await props.save('reports', {
    kind: props.kind,
    action,
    notes: text,
    worker_ids: changes,
    excluded_images: excluded,
  });
  saving = false;
  if (!ok && !current.value?.final) {
    conflict.value =
      version !== props.round.version &&
      (Object.keys(changes).length > 0 ||
        Object.keys(excluded).length > 0 ||
        JSON.stringify(input) !== JSON.stringify(current.value?.notes));
    notes.value = input;
    workerChanges.value = changes;
    imageChanges.value = excluded;
  }
}
function confirmationMessage() {
  if (props.kind === 'PLAN') return '현재 대상과 작업계획서를 이 판에 고정합니다.';
  if (props.round.phase === 'CLOSED') return '개정판을 확정합니다. 기존 SR 처리 내역은 유지됩니다.';
  const count = props.round.completionCount;
  if (!count) return '결과서를 확정하고 회차를 마감합니다. 새로 처리 완료할 SR이 없습니다.';
  return `결과서를 확정하면 배포 대상 SR ${count}건이 자동으로 처리 완료됩니다. 요청자와 담당자에게 완료 메일을 보냅니다.`;
}
function confirm() {
  q.dialog({
    title: labels[props.kind] + ' 확정',
    message: confirmationMessage(),
    cancel: '취소',
    focus: 'cancel',
    ok: '확정',
  }).onOk(() => {
    void change('confirm');
  });
}
async function download({ extension, label }: DownloadFormat) {
  const report = current.value;
  if (!report || busy.value || dirty.value || downloading.value) return;
  downloading.value = extension;
  try {
    const { data } = await api.get<Blob>(
      [srDeploymentApi, props.round.id, 'reports', report.kind, report.edition, extension].join(
        '/',
      ),
      {
        responseType: 'blob',
        params: { version: props.round.version },
      },
    );
    const filename = report.filename.replace(/\.hwpx$/i, '.' + extension);
    if (exportFile(filename, data) !== true) throw new Error('download');
  } catch (e) {
    const stale = (e as { response?: { status: number } }).response?.status === 409;
    q.notify({
      type: 'negative',
      message: stale
        ? '자료가 변경되었습니다. 새로고침 후 저장해 주세요.'
        : label + ' 파일을 저장하지 못했습니다. 다시 시도해 주세요.',
    });
  } finally {
    downloading.value = null;
  }
}
// Browsers also use the tab title for PDF metadata and the suggested filename.
watchEffect((onCleanup) => {
  const report = current.value;
  const heading = report?.pages[0]?.[0];
  if (report?.kind !== 'RESULT' || heading?.type !== 'title') return;
  let previousTitle: string | undefined;
  const beforePrint = () => {
    previousTitle ??= document.title;
    document.title = heading.text;
  };
  const afterPrint = () => {
    if (previousTitle === undefined) return;
    document.title = previousTitle;
    previousTitle = undefined;
  };
  window.addEventListener('beforeprint', beforePrint);
  window.addEventListener('afterprint', afterPrint);
  onCleanup(() => {
    window.removeEventListener('beforeprint', beforePrint);
    window.removeEventListener('afterprint', afterPrint);
    afterPrint();
  });
});
function print() {
  window.print();
}
</script>
<style scoped>
.report-tools {
  border-bottom: 1px solid var(--dep-line);
  container-type: inline-size;
}
.report-header,
.report-files,
.report-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.report-header {
  flex: 1 0 auto;
}
.report-files {
  gap: 2px;
}
.report-files .q-btn {
  padding-inline: 9px;
}
.report-tools .q-select {
  min-width: 132px;
}
.edit-guide {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--dep-muted);
}
.edit-guide.pending {
  color: var(--q-primary);
}
@container (761px <= width <= 980px) or (max-width: 480px) {
  .edit-guide:not(.pending, .uploading) {
    display: none;
  }
}
@container (max-width: 760px) {
  .report-header {
    flex-basis: 100%;
    flex-wrap: wrap;
  }
  .report-actions {
    margin-left: auto;
  }
}
@container (max-width: 480px) {
  .edit-guide {
    order: 1;
    flex-basis: 100%;
  }
  .report-files {
    width: 100%;
    justify-content: space-between;
  }
  .report-files .q-btn {
    padding-inline: 4px;
  }
}
@media (min-width: 1150px) {
  .report-tools {
    scroll-margin-top: 64px;
  }
  .preview-toolbar {
    position: sticky;
    top: 64px;
    z-index: 3;
    background: var(--bo-surface);
  }
}
.report-layout {
  padding: 24px max(16px, calc((100% - 860px) / 2)) 40px;
  background: #f2f4f8;
}
.q-banner {
  margin: 14px var(--dep-pad);
}
.report-update {
  padding: 12px 16px;
  word-break: keep-all;
  overflow-wrap: anywhere;
}
.update-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px 16px;
}
.update-message {
  flex: 1 1 26rem;
  min-width: 0;
  line-height: 1.6;
}
.update-message strong {
  margin-right: 6px;
}
.update-heading .q-btn {
  font-size: 13px;
  scroll-margin-top: 190px;
}
.change-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  padding: 0;
  margin: 6px 0 0;
  list-style: none;
  font-size: 13px;
}
.change-list li {
  max-width: 100%;
}
.change-list li::before {
  content: '·';
  margin-right: 5px;
}
@media (max-width: 680px) {
  .update-message strong {
    display: block;
  }
  .update-heading .q-btn {
    width: 100%;
  }
  .report-layout {
    padding: 10px 6px;
  }
}
</style>
