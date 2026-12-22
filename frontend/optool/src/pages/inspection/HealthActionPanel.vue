<template>
  <div class="action-panel" :aria-busy="loading || saving || deleting">
    <header class="action-heading">
      <h3>조치 내역</h3>
      <div v-if="action && !editing && !loading && !loadError" class="action-buttons">
        <q-btn
          v-if="isInternal"
          flat
          dense
          no-caps
          icon="edit"
          label="수정"
          color="primary"
          :disable="deleting"
          @click="startEdit"
        />
        <q-btn
          v-if="isInternal"
          flat
          dense
          no-caps
          icon="delete_outline"
          label="삭제"
          color="grey-7"
          @click="confirmDelete"
          :loading="deleting"
        />
      </div>
    </header>
    <div v-if="loading" class="action-feedback" role="status">
      <q-spinner size="22px" color="primary" /><span>조치 내역을 불러오는 중입니다.</span>
    </div>
    <div v-else-if="loadError" class="action-feedback" role="alert">
      <span>조치 내역을 불러오지 못했습니다.</span
      ><q-btn outline no-caps color="primary" label="다시 불러오기" @click="load" />
    </div>
    <template v-else-if="action && !editing">
      <div class="action-content">
        <div class="action-byline">
          <span class="action-status" :class="{ resolved: action.isResolved }">{{
            actionStates[savedActionStatus(action.isResolved)].label
          }}</span
          ><span>{{ action.actor }}</span
          ><time>{{ displayDate(action.updatedAt || action.createdAt) }}</time>
        </div>
        <p v-if="action.memo" class="memo-box">{{ action.memo }}</p>
        <div v-if="action.images.length" class="action-evidence">
          <h4>
            증빙 이미지 <span>{{ action.images.length }}</span>
          </h4>
          <div class="action-images">
            <button
              v-for="(img, i) in action.images"
              :key="i"
              type="button"
              class="action-thumb"
              :aria-label="`조치 증빙 이미지 ${i + 1} 확대`"
              @click="
                previewImg = img;
                previewDialog = true;
              "
            >
              <q-img :src="img" fit="cover" /><span><q-icon name="zoom_in" size="16px" />확대</span>
            </button>
          </div>
        </div>
      </div>
    </template>
    <div v-else-if="!editing" class="action-feedback">
      <q-icon name="assignment" size="30px" color="grey-5" />
      <span>등록된 조치 내역이 없습니다.</span>
      <q-btn
        v-if="isInternal"
        outline
        no-caps
        color="primary"
        icon="add"
        label="조치 등록"
        @click="startEdit"
      />
    </div>
    <div v-if="editing" class="action-editor">
      <div class="action-editor-heading">
        <strong>{{ action ? '조치 수정' : '조치 등록' }}</strong>
        <q-btn-toggle
          v-model="form.isResolved"
          aria-label="조치 상태"
          unelevated
          dense
          no-caps
          toggle-color="primary"
          :disable="saving"
          :options="actionOptions"
        />
      </div>
      <ActionEvidenceInput
        v-model="form.images"
        v-model:reading="processingImages"
        :disabled="saving"
        allow-bmp
      >
        <q-input
          v-model="form.memo"
          type="textarea"
          outlined
          autogrow
          :label="form.isResolved ? '조치 내용 (필수)' : '조치 내용'"
          :aria-required="form.isResolved === true"
          placeholder="확인한 내용과 수행한 조치를 작성해 주세요."
          :disable="saving"
        />
      </ActionEvidenceInput>
      <div class="action-editor-footer">
        <q-btn flat no-caps label="취소" :disable="saving || processingImages" @click="cancelEdit" /><q-btn
          unelevated
          no-caps
          color="primary"
          label="저장"
          @click="save"
          :disable="needsMemo"
          :loading="saving || processingImages"
        />
      </div>
    </div>
  </div>
  <InspectionImagePreview
    v-model="previewDialog"
    :src="previewImg"
    :title="`${hostName} · 조치 증빙`"
  />
</template>
<script setup lang="ts">
import { ref, computed, onBeforeUnmount, watch } from 'vue';
import { useQuasar } from 'quasar';
import { api } from 'boot/axios';
import { useAuthStore } from 'stores/auth';
import ActionEvidenceInput from 'src/components/inspection/ActionEvidenceInput.vue';
import InspectionImagePreview from 'src/components/inspection/InspectionImagePreview.vue';
import type { ReportAction } from 'src/services/inspectionReports';
import { actionOptions, actionStates, savedActionStatus } from 'src/utils/inspectionResources';

const props = defineProps<{
  reportId: string;
  hostName: string;
  initialAction?: ReportAction | null;
}>();
const emit = defineEmits<{ changed: [] }>();

const $q = useQuasar();
const auth = useAuthStore();
const isInternal = computed(() => auth.me?.isInternal !== false);
const action = ref<ReportAction | null>(null);
const editing = ref(false);
const saving = ref(false);
const processingImages = ref(false);
const deleting = ref(false);
const loading = ref(false),
  loadError = ref(false);
let request = 0;

const form = ref<Pick<ReportAction, 'memo' | 'images' | 'isResolved'>>({
  memo: '', images: [], isResolved: true,
});
const needsMemo = computed(() => form.value.isResolved === true && !form.value.memo.trim());

const previewDialog = ref(false);
const previewImg = ref('');

function displayDate(value?: string | null) {
  if (!value) return '';
  // The health action API formats UTC timestamps without a zone.
  const utcTime = /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(value);
  const date = new Date(utcTime ? value.replace(' ', 'T') + 'Z' : value);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat('sv-SE', {
        timeZone: 'Asia/Seoul',
        dateStyle: 'short',
        timeStyle: 'short',
      }).format(date);
}
async function load() {
  const token = ++request;
  // Asset history already supplies this one action, including its evidence.
  if (props.initialAction) {
    action.value = props.initialAction;
    loading.value = false;
    loadError.value = false;
    return;
  }
  loading.value = true;
  loadError.value = false;
  action.value = null;
  try {
    const res = await api.get<ReportAction[]>(`/health-reports/${props.reportId}/actions`);
    if (token === request)
      action.value = res.data.find((a) => a.hostName === props.hostName) ?? null;
  } catch {
    if (token === request) loadError.value = true;
  } finally {
    if (token === request) loading.value = false;
  }
}

function startEdit() {
  if (action.value) {
    form.value = {
      memo: action.value.memo,
      images: [...action.value.images],
      isResolved: action.value.isResolved,
    };
  } else {
    form.value = { memo: '', images: [], isResolved: true };
  }
  editing.value = true;
}

function cancelEdit() {
  editing.value = false;
}

async function save() {
  if (processingImages.value || saving.value || needsMemo.value) return;
  saving.value = true;
  try {
    const res = await api.post<ReportAction>(
      `/health-reports/${props.reportId}/actions/${encodeURIComponent(props.hostName)}`,
      { memo: form.value.memo, images: form.value.images, is_resolved: form.value.isResolved },
    );
    action.value = res.data;
    editing.value = false;
    emit('changed');
    $q.notify({ type: 'positive', message: '조치 내역이 저장되었습니다.' });
  } catch {
    $q.notify({ type: 'negative', message: '저장에 실패했습니다.' });
  } finally {
    saving.value = false;
  }
}

function confirmDelete() {
  $q.dialog({
    title: '조치 내역 삭제',
    message: '이 조치 내역을 삭제하시겠습니까?',
    cancel: true,
    ok: { label: '삭제', color: 'negative' },
  }).onOk(() => {
    void (async () => {
      deleting.value = true;
      try {
        await api.delete(
          `/health-reports/${props.reportId}/actions/${encodeURIComponent(props.hostName)}`,
        );
        action.value = null;
        emit('changed');
        $q.notify({ type: 'positive', message: '삭제되었습니다.' });
      } catch {
        $q.notify({ type: 'negative', message: '삭제에 실패했습니다.' });
      } finally {
        deleting.value = false;
      }
    })();
  });
}

watch(() => [props.reportId, props.hostName], load, { immediate: true });
onBeforeUnmount(() => {
  ++request;
});
</script>
<style scoped>
.action-panel {
  color: #25364a;
}
.action-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px;
  border-bottom: 1px solid #edf0f4;
}
.action-heading h3 {
  font-size: 15px;
  font-weight: 650;
  line-height: 1.5;
  margin: 0;
}
.action-buttons {
  display: flex;
  gap: 10px;
}
.action-buttons .q-btn {
  font-size: 12px;
}
.action-content,
.action-editor {
  padding: 20px;
}
.action-byline {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  font-size: 12px;
  color: #73849a;
}
.action-status {
  padding: 4px 8px;
  border-radius: 5px;
  background: #fff3df;
  color: #995517;
  font-weight: 500;
}
.action-status.resolved {
  background: #edf6f2;
  color: #347166;
}
.memo-box {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 14px;
  line-height: 1.9;
  margin: 18px 0 0;
}
.action-evidence {
  margin-top: 24px;
}
.action-evidence h4 {
  font-size: 12px;
  line-height: 1.5;
  font-weight: 500;
  color: #718299;
  margin: 0 0 10px;
}
.action-evidence h4 span {
  margin-left: 4px;
  color: #365f87;
}
.action-images {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}
.action-thumb {
  position: relative;
  display: block;
  padding: 0;
  width: 124px;
  height: 92px;
  border-radius: 8px;
  border: 1px solid #dce4ee;
  overflow: hidden;
  background: #f4f6f9;
}
button.action-thumb {
  cursor: zoom-in;
}
button.action-thumb:focus-visible {
  outline: 2px solid var(--q-primary);
  outline-offset: 3px;
}
.action-thumb .q-img {
  width: 100%;
  height: 100%;
}
.action-thumb > span {
  position: absolute;
  right: 5px;
  bottom: 5px;
  display: flex;
  align-items: center;
  gap: 3px;
  padding: 2px 5px;
  background: #fff;
  color: #435971;
  border-radius: 4px;
  font-size: 10px;
}
.action-feedback {
  padding: 28px 20px;
  display: flex;
  align-items: center;
  flex-direction: column;
  gap: 14px;
  font-size: 13px;
  color: #78899b;
  text-align: center;
}
.action-feedback .q-btn {
  font-size: 12px;
}
.action-editor-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 20px;
  font-size: 13px;
}
.action-editor-heading strong {
  font-weight: 500;
}
.action-editor-heading :deep(.q-btn) {
  font-size: 12px;
  padding: 6px 10px;
}
.action-editor-heading :deep(.q-btn-toggle) {
  border: 1px solid #c9d0db;
  border-radius: 7px;
}
.action-editor :deep(textarea) {
  min-height: 104px;
  font-size: 14px;
  line-height: 1.8;
}
.action-editor-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 24px;
}
@media (max-width: 599px) {
  .action-heading {
    padding: 16px;
  }
  .action-buttons {
    gap: 2px;
  }
  .action-content,
  .action-editor {
    padding: 16px;
  }
}
</style>

<style>
body.body--dark .action-panel {
  color: #e2e8f0;
}
body.body--dark .action-heading {
  border-bottom-color: #334155;
}
body.body--dark .action-byline,
body.body--dark .action-feedback,
body.body--dark .action-evidence h4 {
  color: #aebed0;
}
body.body--dark .action-status {
  background: #46331e;
  color: #f5cc8f;
}
body.body--dark .action-status.resolved {
  background: #173b33;
  color: #9de2c3;
}
body.body--dark .action-evidence h4 span {
  color: #9bc9f1;
}
body.body--dark .action-thumb {
  background: #182334;
  border-color: #46566d;
}
body.body--dark .action-thumb > span {
  background: #26364b;
  color: #d5e2f0;
}
body.body--dark .img-remove {
  background: #334155 !important;
  color: #f1f5f9 !important;
}
body.body--dark .action-editor .q-field__control {
  background: #182334;
  color: #e2e8f0;
}
body.body--dark .action-editor .q-field__control::before {
  border-color: #53657d;
}
body.body--dark .action-editor .q-field__native,
body.body--dark .action-editor .q-field__label,
body.body--dark .action-editor .q-field__bottom {
  color: #d3deeb;
}
</style>
