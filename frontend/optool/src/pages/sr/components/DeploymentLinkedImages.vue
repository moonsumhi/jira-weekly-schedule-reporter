<template>
  <div class="report-photos" :class="{ compact: !inline }">
    <div v-for="(src, i) in visible" :key="src" class="photo">
      <img :src="src" :alt="field.title + ' 사진 ' + (i + 1)" />
      <div class="photo-caption">
        작업결과서
        <button
          type="button"
          class="remove"
          :disabled="disabled"
          :aria-label="field.editorLabel + ' 사진 ' + (i + 1) + ' 삭제'"
          @click="toggleLinkedImage(field, src)"
        >
          <q-icon name="delete_outline" size="17px" />
          삭제
          <q-tooltip>배포결과서에서만 삭제하고 원본 작업결과서에는 남겨 둡니다.</q-tooltip>
        </button>
      </div>
    </div>
    <div v-if="inline || excluded.length" class="photo-actions">
      <template v-if="inline">
        <input
          ref="picker"
          type="file"
          hidden
          multiple
          :accept="imageTypes.join(',')"
          @change="chooseFiles"
        />
        <button
          type="button"
          :disabled="disabled"
          :aria-label="field.editorLabel + ' 이미지 추가'"
          @click="picker?.click()"
        >
          <q-icon name="add_photo_alternate" size="17px" />
          이미지 추가
        </button>
      </template>
      <button
        v-if="excluded.length"
        type="button"
        :aria-expanded="expanded"
        :disabled="disabled"
        @click="expanded = !expanded"
      >
        삭제한 이미지 {{ excluded.length }}장
        <q-icon :name="expanded ? 'expand_less' : 'expand_more'" size="16px" />
      </button>
      <div v-if="expanded && excluded.length" class="removed">
        <button
          v-for="(src, i) in excluded"
          :key="src"
          type="button"
          :disabled="disabled"
          :aria-label="field.editorLabel + ' 삭제한 사진 ' + (i + 1) + ' 복원'"
          @click="toggleLinkedImage(field, src)"
        >
          <img :src="src" alt="" />
          복원
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, inject, ref, watch } from 'vue';
import type { ReportField } from './deploymentReportFields';
import { imageTypes, planImagesKey } from './deploymentPlanImages';

const props = defineProps<{ field: ReportField; busy: boolean; inline?: boolean }>();
const emit = defineEmits<{ add: [files: File[]] }>();
const { uploading, imageChanges, toggleLinkedImage } = inject(planImagesKey)!;
const disabled = computed(() => props.busy || uploading.value);
const picker = ref<HTMLInputElement>();
const expanded = ref(false);
const excluded = computed(() => imageChanges.value[props.field.key] ?? props.field.savedExcluded);
const visible = computed(() => props.field.linkedImages.filter((src) => !excluded.value.includes(src)));
watch(excluded, (list) => {
  if (!list.length) expanded.value = false;
});

function chooseFiles(event: Event) {
  const input = event.target as HTMLInputElement;
  emit('add', Array.from(input.files || []));
  input.value = '';
}
</script>

<style scoped lang="scss">
.photo {
  margin-top: 6px;
  break-inside: avoid;
  img {
    display: block;
    max-width: 100%;
    max-height: 92mm;
    margin: 0 auto;
  }
}
@media screen {
  .photo {
    border: 1px solid var(--bo-border);
    border-radius: var(--bo-control-radius);
    overflow: hidden;
  }
  .compact .photo img {
    max-height: 170px;
  }
}
.photo-caption {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  padding-inline: 8px 4px;
  font: 500 12px/1.4 system-ui, sans-serif;
  color: var(--bo-secondary);
  background: var(--bo-surface-subtle);
}
.photo-actions,
.removed {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
  margin-top: 6px;
}
button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  background: transparent;
  border: 0;
  padding: 4px;
  min-height: 30px;
  border-radius: 4px;
  cursor: pointer;
  color: var(--bo-accent-ink);
  font: 500 12px/1.4 system-ui, sans-serif;
  &:hover,
  &:focus-visible {
    background: var(--bo-accent-soft);
  }
  &:disabled {
    cursor: default;
    opacity: 0.5;
  }
}
.remove {
  color: var(--bo-danger);
  &:hover,
  &:focus-visible {
    background: color-mix(in srgb, var(--bo-danger) 8%, transparent);
  }
}
.removed {
  flex-basis: 100%;
  button {
    flex-direction: column;
    border: 1px solid var(--bo-border);
  }
  img {
    width: 84px;
    height: 58px;
    object-fit: contain;
  }
}
@media print {
  .photo-caption,
  .photo-actions {
    display: none;
  }
}
</style>
