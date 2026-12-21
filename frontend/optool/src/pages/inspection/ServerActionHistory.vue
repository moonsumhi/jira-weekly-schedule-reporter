<template>
  <section class="server-action-history" aria-label="서버 조치 이력" :aria-busy="loading">
    <header>
      <h3>서버 조치 이력</h3>
    </header>
    <div v-if="loading" class="history-feedback" role="status">
      <q-spinner size="20px" color="primary" /> 조치 이력을 불러오는 중입니다.
    </div>
    <div v-else-if="error" class="history-feedback" role="alert">
      {{ error }}
      <q-btn flat dense color="primary" label="다시 불러오기" @click="load" />
    </div>
    <div v-else-if="!entries.length" class="history-feedback">다른 점검에서 등록한 조치가 없습니다.</div>
    <template v-else>
      <article v-for="entry in entries.slice(0, visible)" :key="entry.id">
        <div class="history-heading">
          <strong>{{ entry.reportDate }} 점검</strong>
          <span class="history-status" :class="savedActionStatus(entry.isResolved)">
            {{ actionStates[savedActionStatus(entry.isResolved)].label }}
          </span>
          <span v-if="entry.hostName !== hostName" class="history-meta">{{ entry.hostName }}</span>
        </div>
        <dl>
          <template v-if="entry.problems.length">
            <dt>당시 문제</dt>
            <dd>{{ entry.problems.join(' · ') }}</dd>
          </template>
          <dt>조치 내용</dt>
          <dd>{{ entry.memo || '내용 미입력' }}</dd>
        </dl>
        <div class="history-meta">
          {{ entry.actor || '조치자 미등록' }} · {{ fmtDatetimeKst(entry.updatedAt || entry.createdAt) }}
          <q-btn
            v-if="entry.imageCount"
            flat dense no-caps size="sm" color="primary" icon="attach_file"
            :label="images[entry.id] ? '증빙 접기' : `증빙 ${entry.imageCount}장 보기`"
            :aria-expanded="!!images[entry.id]"
            :loading="loadingImages[entry.id]"
            @click="toggleImages(entry.id)"
          />
        </div>
        <div v-if="imageErrors[entry.id]" role="alert" class="text-caption text-negative">
          {{ imageErrors[entry.id] }}
        </div>
        <div v-if="images[entry.id]" class="history-images">
          <button v-for="(image, i) in images[entry.id]" :key="i" type="button"
            :aria-label="`${entry.reportDate} 증빙 이미지 ${i + 1} 확대`"
            @click="preview = { src: image, title: `${entry.hostName} · ${entry.reportDate} 조치 증빙` }">
            <img :src="image" alt="" />
          </button>
        </div>
      </article>
      <q-btn v-if="entries.length > visible" flat no-caps class="full-width q-my-sm" color="primary"
        :label="`이력 더 보기 (${entries.length - visible}건 남음)`" @click="visible += pageSize" />
    </template>
    <InspectionImagePreview v-if="preview" :model-value="true" :src="preview.src" :title="preview.title"
      @update:model-value="preview = null" />
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue';
import InspectionImagePreview from 'src/components/inspection/InspectionImagePreview.vue';
import {
  getServerActionHistory, getServerActionImages, type ResourceActionHistoryItem,
} from 'src/services/inspectionResources';
import { actionStates, savedActionStatus } from 'src/utils/inspectionResources';
import { fmtDatetimeKst } from 'src/utils/time/kst';
import { getErrorMessage } from 'src/utils/http/error';

const props = defineProps<{ sourceId: string; rowKey: string; hostName: string }>();
const pageSize = 5;
const visible = ref(pageSize);
const entries = ref<ResourceActionHistoryItem[]>([]);
const loading = ref(true);
const error = ref('');
const images = ref<Record<string, string[]>>({});
const imageErrors = ref<Record<string, string>>({});
const loadingImages = ref<Record<string, boolean>>({});
const preview = ref<{ src: string; title: string } | null>(null);

async function load() {
  loading.value = true;
  error.value = '';
  try {
    entries.value = await getServerActionHistory(props.sourceId, props.rowKey);
  } catch (e) {
    error.value = getErrorMessage(e, '서버 조치 이력을 불러오지 못했습니다.');
  } finally {
    loading.value = false;
  }
}
async function toggleImages(id: string) {
  if (images.value[id]) {
    delete images.value[id];
    return;
  }
  loadingImages.value[id] = true;
  imageErrors.value[id] = '';
  try {
    const result = await getServerActionImages(props.sourceId, props.rowKey, id);
    if (result.length) images.value[id] = result;
    else imageErrors.value[id] = '표시할 증빙 이미지가 없습니다.';
  } catch (e) {
    imageErrors.value[id] = getErrorMessage(e, '증빙 이미지를 불러오지 못했습니다.');
  } finally {
    loadingImages.value[id] = false;
  }
}
onMounted(load);
</script>

<style scoped>
.server-action-history { --line: #e7edf4; --muted: #65778c; font-size: 13px; overflow-wrap: anywhere; }
.history-heading, .history-meta {
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px;
}
.server-action-history header { padding: 18px 20px; }
h3 { margin: 0; font-size: 15px; font-weight: 650; line-height: 1.5; }
.history-heading strong { font-size: 14px; font-weight: 600; }
article, .history-feedback { border-top: 1px solid var(--line); padding: 18px 20px; }
.history-feedback, .history-meta, dt { color: var(--muted); font-size: 12px; }
.history-feedback { text-align: center; }
.history-status { font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 4px; }
.history-status.pending { background: #fff2df; color: #944a0c; }
.history-status.resolved { background: #e2f5eb; color: #15604e; }
.history-status.unregistered { background: #f3f4f6; color: #536477; }
dl { display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 8px 12px; line-height: 1.75; margin: 12px 0; }
dt { padding-top: 1px; }
dd { margin: 0; white-space: pre-wrap; }
.history-images { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.history-images button { border: 1px solid var(--line); border-radius: 6px; padding: 0; overflow: hidden; cursor: zoom-in; }
.history-images img { width: 110px; height: 75px; object-fit: cover; display: block; }
:global(body.body--dark .server-action-history) { --line: #34445a; --muted: #aebed0; }
@media (max-width: 599px) {
  .server-action-history header, article, .history-feedback { padding: 16px; }
  dl { grid-template-columns: minmax(0, 1fr); gap: 4px; }
  dt:not(:first-child) { margin-top: 6px; }
}
</style>
