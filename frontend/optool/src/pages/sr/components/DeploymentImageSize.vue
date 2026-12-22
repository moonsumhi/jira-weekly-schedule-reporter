<template>
  <q-dialog v-model="open" aria-labelledby="plan-image-size-title" @hide="emit('close')">
    <q-card class="image-size">
      <header>
        <h3 id="plan-image-size-title">이미지 편집</h3>
        <q-btn flat round dense icon="close" aria-label="닫기" v-close-popup />
      </header>
      <div class="preview">
        <img
          :src="target.url"
          alt="크기 미리보기"
          :style="width ? { width: width + '%', maxHeight: width + '%' } : {}"
        />
      </div>
      <div class="size-controls">
        <div class="width-label">
          <label for="plan-image-width">표 안의 너비</label>
          <output for="plan-image-width">{{ width === null ? '자동' : width + '%' }}</output>
        </div>
        <input
          id="plan-image-width"
          type="range"
          min="10"
          max="100"
          :value="width ?? 100"
          :aria-valuetext="width === null ? '자동' : width + '%'"
          @input="width = ($event.target as HTMLInputElement).valueAsNumber"
          @keydown.enter.prevent="apply"
        />
        <div class="presets">
          <button
            v-for="size in [25, 50, 75, 100]"
            :key="size"
            type="button"
            :aria-pressed="width === size"
            @click="width = size"
          >
            {{ size }}%
          </button>
        </div>
      </div>
      <footer>
        <q-btn
          flat
          dense
          color="negative"
          icon="delete_outline"
          label="삭제"
          aria-label="이미지 삭제"
          @click="remove"
        />
        <q-btn flat dense icon="restart_alt" label="자동 맞춤" @click="width = null" />
        <q-space />
        <q-btn flat label="취소" v-close-popup />
        <q-btn unelevated color="primary" label="적용" @click="apply" />
      </footer>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { ref } from 'vue';
import { planImageWidth, type ImageSizeTarget } from './deploymentPlanImages';

const props = defineProps<{ target: ImageSizeTarget }>();
const emit = defineEmits<{ close: [] }>();
const open = ref(true);
const initial = planImageWidth(props.target.url);
const width = ref(initial);

function apply() {
  if (width.value !== initial) props.target.apply(width.value);
  open.value = false;
}
function remove() {
  props.target.remove();
  open.value = false;
}
</script>

<style scoped lang="scss">
.image-size {
  width: 460px;
  max-width: calc(100vw - 24px);
  background: var(--bo-surface);
  color: var(--bo-text);
}
header,
footer,
.width-label,
.presets {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
header {
  padding: 14px 16px 14px 20px;
  h3 {
    margin: 0;
    font: inherit;
    font-size: 17px;
    font-weight: 700;
  }
}
.preview {
  display: grid;
  place-items: center;
  grid-template: minmax(0, 1fr) / minmax(0, 1fr);
  height: clamp(118px, 31vh, 240px);
  margin-inline: 20px;
  border: 1px solid var(--bo-border);
  background: var(--bo-surface-subtle);
  img {
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
  }
}
.size-controls {
  padding: 18px 20px 20px;
}
.width-label {
  font-weight: 600;
  output {
    color: var(--bo-accent-ink);
    font-variant-numeric: tabular-nums;
  }
}
input {
  display: block;
  accent-color: var(--q-primary);
  cursor: pointer;
  width: 100%;
  height: 32px;
  margin: 1px 0 8px;
}
.presets button {
  flex: 1;
  min-height: 34px;
  font: inherit;
  color: var(--bo-secondary);
  cursor: pointer;
  background: var(--bo-surface);
  border: 1px solid var(--bo-border-strong);
  border-radius: var(--bo-control-radius);
  &:hover,
  &[aria-pressed='true'] {
    border-color: var(--q-primary);
    color: var(--bo-accent-ink);
    background: var(--bo-accent-soft);
  }
}
footer {
  padding: 12px 16px;
  flex-wrap: wrap;
  border-top: 1px solid var(--bo-border);
  :deep(.q-icon) {
    font-size: 18px;
    margin-right: 4px;
  }
}
</style>
