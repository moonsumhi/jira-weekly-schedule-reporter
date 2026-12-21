<template>
  <div class="evidence-input" @paste="pasteImages">
    <slot />
    <div class="evidence-tools">
      <q-btn
        flat
        dense
        no-caps
        color="primary"
        icon="add_photo_alternate"
        label="증빙 이미지 추가"
        :loading="reading"
        :disable="disabled || reading"
        @click="fileInput?.click()"
      />
      <input
        ref="fileInput"
        type="file"
        class="hidden"
        :accept="types.join(',')"
        multiple
        @change="selectFiles"
      />
      <span>붙여넣기 가능 · 장당 3MB 이하</span>
    </div>
    <div v-if="images.length" class="evidence-list">
      <div v-for="(src, i) in images" :key="i" class="evidence-item">
        <button
          type="button"
          class="evidence-thumb"
          :aria-label="`증빙 이미지 ${i + 1} 확대`"
          @click="preview = src"
        >
          <img :src="src" :alt="`조치 증빙 ${i + 1}`" />
        </button>
        <q-btn
          round
          dense
          unelevated
          size="sm"
          icon="close"
          color="white"
          text-color="grey-8"
          class="remove-image"
          :aria-label="`증빙 이미지 ${i + 1} 삭제`"
          :disable="disabled || reading"
          @click="images = images.filter((_, index) => index !== i)"
        />
      </div>
    </div>
    <InspectionImagePreview
      :model-value="!!preview"
      :src="preview"
      title="조치 증빙"
      @update:model-value="preview = ''"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useQuasar } from 'quasar';
import InspectionImagePreview from './InspectionImagePreview.vue';

const props = defineProps<{ disabled: boolean; allowBmp?: boolean }>();
const images = defineModel<string[]>({ required: true });
const reading = defineModel<boolean>('reading', { required: true });
const $q = useQuasar();
const fileInput = ref<HTMLInputElement | null>(null);
const preview = ref('');
const types = computed(() => [
  'image/png', 'image/jpeg', 'image/webp', 'image/gif', ...(props.allowBmp ? ['image/bmp'] : []),
]);

function selectFiles(event: Event) {
  const input = event.target as HTMLInputElement;
  const files = Array.from(input.files ?? []);
  input.value = '';
  void addImages(files);
}

function pasteImages(event: ClipboardEvent) {
  const clipboard = event.clipboardData;
  if (!clipboard) return;
  const files = Array.from(clipboard.files).filter((file) => file.type.startsWith('image/'));
  if (!files.length) {
    for (const item of clipboard.items) {
      if (item.kind !== 'file' || !item.type.startsWith('image/')) continue;
      const file = item.getAsFile();
      if (file) files.push(file);
    }
  }
  if (!files.length) return;
  event.preventDefault();
  void addImages(files);
}

function readImage(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = reader.onabort = reject;
    reader.readAsDataURL(file);
  });
}

async function addImages(files: File[]) {
  if (props.disabled || reading.value || !files.length) return;
  reading.value = true;
  const added: string[] = [];
  try {
    for (const file of files) {
      if (!types.value.includes(file.type)) {
        $q.notify({ type: 'warning', message: '지원하지 않는 이미지 형식입니다.' });
      } else if (file.size > 3 * 1024 * 1024) {
        $q.notify({ type: 'warning', message: '이미지는 한 장당 3MB 이하로 선택해 주세요.' });
      } else {
        try {
          added.push(await readImage(file));
        } catch {
          $q.notify({ type: 'negative', message: '이미지를 읽지 못했습니다. 다시 선택해 주세요.' });
        }
      }
    }
    if (added.length) images.value = [...images.value, ...added];
  } finally {
    reading.value = false;
  }
}
</script>

<style scoped>
.evidence-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  margin-top: 12px;
  font-size: 12px;
  color: var(--bo-muted);
}
.evidence-tools .q-btn {
  font-size: 13px;
}
.evidence-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(100px, 1fr));
  gap: 10px;
  margin-top: 12px;
}
.evidence-item {
  position: relative;
}
.evidence-thumb {
  display: block;
  width: 100%;
  height: 88px;
  padding: 0;
  overflow: hidden;
  background: var(--bo-canvas);
  border: 1px solid var(--bo-line, #dce4ee);
  border-radius: 8px;
  cursor: zoom-in;
}
.evidence-thumb img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.remove-image {
  position: absolute;
  top: 4px;
  right: 4px;
  box-shadow: 0 1px 5px #0003;
}
</style>
