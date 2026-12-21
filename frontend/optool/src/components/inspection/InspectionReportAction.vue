<template>
  <div class="report-action" :class="view">
    <span v-if="view === 'full' || view === 'status'" class="action-state" :class="status">
      {{ actionStates[status].label }}
    </span>
    <q-btn
      v-if="editable && view !== 'details'"
      flat
      dense
      no-caps
      color="primary"
      icon="edit"
      size="sm"
      :label="action ? '조치 수정' : '조치 작성'"
      :aria-label="`${hostName} ${action ? '조치 수정' : '조치 작성'}`"
      class="action-edit screen-only"
      @click="emit('edit')"
    />
    <template v-if="view === 'full' || view === 'details'">
      <p v-if="sourceNote" class="source-note"><span>점검표 기록</span>{{ sourceNote }}</p>
      <p v-if="action?.memo" class="action-memo">{{ action.memo }}</p>
      <p v-else-if="!sourceNote && !action?.images.length" class="action-empty">
        등록된 조치 내용이 없습니다.
      </p>
      <div v-if="action?.images.length" class="evidence-images">
        <button
          v-for="(img, i) in action.images"
          :key="i"
          type="button"
          class="evidence-image"
          :aria-label="`${hostName} 조치 증빙 ${i + 1} 크게 보기`"
          @click="
            previewImage = img;
            previewOpen = true;
          "
        >
          <img :src="img" :alt="`${hostName} 조치 증빙 ${i + 1}`" />
        </button>
      </div>
      <p v-if="action" class="action-author">
        {{
          [action.actor, action.updatedAt ? reportTime(action.updatedAt) : '']
            .filter(Boolean)
            .join(' · ')
        }}
      </p>
    </template>
  </div>
  <InspectionImagePreview
    v-if="previewOpen"
    v-model="previewOpen"
    :src="previewImage"
    :title="`${hostName} · 조치 증빙`"
  />
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { reportTime, type ReportAction } from 'src/services/inspectionReports';
import { inspectionActionNote } from 'src/utils/inspectionReportResources';
import { actionStates, savedActionStatus } from 'src/utils/inspectionResources';
import InspectionImagePreview from './InspectionImagePreview.vue';

const props = withDefaults(defineProps<{
  action?: ReportAction | null;
  actionItems?: string;
  hostName: string;
  editable?: boolean;
  view?: 'full' | 'status' | 'details' | 'create';
}>(), { view: 'full' });
const emit = defineEmits<{ edit: [] }>();
const status = computed(() => props.action ? savedActionStatus(props.action.isResolved) : 'unregistered');
const sourceNote = computed(() => inspectionActionNote(props.actionItems));
const previewImage = ref('');
const previewOpen = ref(false);
</script>

<style scoped>
.report-action {
  min-width: 0;
  font-size: 12px;
  line-height: 1.8;
}
.action-state {
  display: inline-block;
  font-size: 11px;
  font-weight: 650;
  white-space: nowrap;
  padding: 2px 7px;
  border-radius: 4px;
}
.action-edit {
  margin-left: 8px;
}
.report-action.status {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}
.status .action-edit,
.create .action-edit {
  margin-left: 0;
}
.action-state.pending {
  color: #1d54af;
  background: #eaf2ff;
}
.action-state.resolved {
  color: #14634c;
  background: #e8f7f1;
}
.action-state.unregistered {
  color: #a23823;
  background: #fff0ed;
}
.details > :first-child {
  margin-top: 0;
}
@media screen {
  :global(body.body--dark .report-action :is(.action-memo, .source-note, .action-empty, .action-author)) {
    color: #cbd5e1;
  }
}
.action-memo,
.source-note {
  margin: 9px 0 0;
  color: #52657a;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.source-note > span {
  display: block;
  color: #8190a0;
  font-size: 10px;
}
.action-author,
.action-empty {
  color: #7e8c9c;
  font-size: 10px;
  margin: 9px 0 0;
  overflow-wrap: anywhere;
}
.evidence-images {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}
.evidence-image {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 140px;
  max-width: 100%;
  height: 110px;
  padding: 5px;
  background: #fff;
  border: 1px solid #e6eaf0;
  border-radius: 4px;
  cursor: zoom-in;
}
.evidence-image:hover {
  border-color: #7c9dbb;
}
.evidence-image:focus-visible {
  outline: 2px solid #397ac1;
  outline-offset: 2px;
}
.evidence-images img {
  display: block;
  max-width: 100%;
  max-height: 100%;
  width: auto;
  height: auto;
  object-fit: contain;
}
@media print {
  .action-edit {
    display: none !important;
  }
  .report-action {
    font-size: 11px;
    line-height: 1.6;
  }
  .action-state {
    print-color-adjust: exact;
  }
  .action-memo,
  .source-note {
    orphans: 3;
    widows: 3;
  }
  .evidence-image {
    display: block;
    width: auto;
    height: auto;
    padding: 0;
    border: 0;
    background: none;
    break-inside: avoid;
  }
  .evidence-images img {
    break-inside: avoid;
    max-height: 150mm;
    width: auto;
    max-width: 100%;
  }
}
</style>
