<template>
  <section v-if="current" class="plan-content" aria-label="SR별 배포 내용">
    <input
      ref="fileInput"
      type="file"
      hidden
      multiple
      :accept="imageTypes.join(',')"
      @change="chooseImages"
    />
    <div class="request-row">
      <component
        :is="many ? 'button' : 'h4'"
        :type="many ? 'button' : undefined"
        class="request-heading"
        :aria-haspopup="many ? 'menu' : undefined"
        :aria-expanded="many ? menuOpen : undefined"
        :disabled="many && busy ? true : undefined"
      >
        <span class="request-number">{{ current.srNo }}</span>
        <span class="request-title">{{ current.title }}</span>
        <q-icon v-if="many" name="expand_more" size="19px" />
        <q-menu
          v-if="many"
          v-model="menuOpen"
          fit
          :offset="[0, 6]"
          max-width="min(600px, 92vw)"
          max-height="360px"
          @hide="search = ''"
        >
          <q-list class="request-list" role="menu" aria-label="편집할 SR 선택">
            <q-input
              v-if="requests.length > 5"
              v-model="search"
              class="q-pa-sm"
              dense
              outlined
              autofocus
              placeholder="SR 번호, 제목 검색"
              aria-label="편집할 SR 검색"
            />
            <q-item
              v-for="request in options"
              :key="request.srId"
              clickable
              v-close-popup
              :active="request.srId === current.srId"
              role="menuitem"
              @click="select(request)"
            >
              <q-item-section>
                <q-item-label caption>{{ request.srNo }}</q-item-label>
                <q-item-label>{{ request.title }}</q-item-label>
              </q-item-section>
              <q-item-section
                v-if="request.fields.some(changed) || (request.worker && changed(request.worker))"
                side
              >
                <q-icon name="edit" size="16px" aria-label="저장 전" />
              </q-item-section>
              <q-item-section v-if="request.srId === current.srId" side>
                <q-icon name="check" size="18px" color="primary" />
              </q-item-section>
            </q-item>
            <q-item v-if="!options.length"
              ><q-item-section>검색 결과가 없습니다.</q-item-section></q-item
            >
          </q-list>
        </q-menu>
      </component>
      <div v-if="many" class="request-pager">
        <span aria-live="polite">{{ index + 1 }} / {{ requests.length }}</span>
        <q-btn
          flat
          dense
          round
          icon="chevron_left"
          aria-label="이전 SR"
          :disable="busy || !index"
          @click="select(requests[index - 1]!)"
        />
        <q-btn
          flat
          dense
          round
          icon="chevron_right"
          aria-label="다음 SR"
          :disable="busy || index === requests.length - 1"
          @click="select(requests[index + 1]!)"
        />
      </div>
    </div>
    <div v-if="current.result" class="result-status">
      <strong>{{ outcomes[current.result.outcome] }}</strong>
      <span v-if="current.result.at">{{ displayTime(current.result.at) }}</span>
      <span>{{ current.result.note }}</span>
    </div>
    <div class="writing-area" :class="{ comparison: !!current.worker }" :inert="busy && !uploading">
      <div class="format-row" :inert="busy">
        <div
          class="format-tools"
          role="group"
          :aria-label="current.fields[focusIndex]?.title + ' 서식'"
        >
          <template v-for="tool in tools" :key="tool.command">
            <span v-if="tool.divide" class="separator" aria-hidden="true"></span>
            <q-btn
              flat
              dense
              round
              :icon="tool.icon"
              :aria-label="tool.label"
              :disable="busy"
              @mousedown.prevent
              @click="editors[focusIndex]?.format(tool.command)"
            >
              <q-tooltip :delay="350">{{ tool.label }}</q-tooltip>
            </q-btn>
          </template>
        </div>
        <div class="mode" role="group" aria-label="입력 방식">
          <button type="button" :aria-pressed="mode === 'wysiwyg'" @click="mode = 'wysiwyg'">
            서식
          </button>
          <button type="button" :aria-pressed="mode === 'markdown'" @click="mode = 'markdown'">
            Markdown
          </button>
        </div>
        <button
          type="button"
          class="compact-mode"
          :aria-pressed="mode === 'markdown'"
          aria-label="Markdown 모드"
          @click="mode = mode === 'markdown' ? 'wysiwyg' : 'markdown'"
        >
          MD
        </button>
      </div>
      <div
        v-for="(field, i) in current.fields"
        :key="field.key"
        :class="['entry', field.name, { active: focusIndex === i }]"
        @focusin="focusIndex = i"
        @focusout="clearEmpty($event, field)"
        @paste.capture="allowsReportImages(field.name) && images.paste($event, imageInserter(i))"
      >
        <div class="entry-label">
          <button type="button" tabindex="-1" @click="editors[i]?.focus()">
            {{ field.title }}
          </button>
          <span v-if="changed(field)" class="edited" aria-label="저장 전"></span>
          <span v-if="(notes[field.key]?.length || 0) > 5000" class="text-negative" role="alert"
            >5,000자 이내로 입력해 주세요.</span
          >
          <button
            v-if="allowsReportImages(field.name)"
            class="add-image"
            type="button"
            :disabled="busy"
            @mousedown.prevent
            :aria-label="field.name === 'detail' ? '이미지 넣기' : field.title + ' 이미지 넣기'"
            @click="pickImages(i)"
          >
            <q-spinner v-if="uploading" size="15px" />
            <q-icon v-else name="add_photo_alternate" size="17px" />
            {{ uploading ? '올리는 중' : '이미지 넣기' }}
            <q-tooltip>파일을 선택하거나 입력란에 이미지를 붙여넣으세요 (Ctrl+V / ⌘V).</q-tooltip>
          </button>
          <button
            v-if="notes[field.key] && notes[field.key] !== field.original"
            type="button"
            class="restore"
            :disabled="busy"
            :aria-label="field.editorLabel + ' 원래 값으로 복원'"
            @click="restore(field, i)"
          >
            <q-icon name="undo" size="15px" /> 복원
            <q-tooltip max-width="300px">{{
              field.original.slice(0, 140) || '비어 있음'
            }}</q-tooltip>
          </button>
        </div>
        <MarkdownEditor
          :ref="(el) => assignEditor(el, i)"
          text-only
          :plugins="allowsReportImages(field.name) ? [images.editorPlugin] : undefined"
          :external-mode="mode"
          :aria-label="field.editorLabel"
          :model-value="emptyKey === field.key ? '' : notes[field.key] || field.original"
          :placeholder="field.hint"
          @update:model-value="update(field, $event)"
        />
        <DeploymentLinkedImages v-if="field.linkedImages.length" :field="field" :busy="busy" />
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, inject, ref } from 'vue';
import { displayTime, outcomes } from 'src/services/srDeployments';
import { allowsReportImages, type ReportField, type reportFields } from './deploymentReportFields';
import { imageTypes, planImagesKey } from './deploymentPlanImages';
import DeploymentLinkedImages from './DeploymentLinkedImages.vue';

const MarkdownEditor = defineAsyncComponent(() => import('src/components/MarkdownEditor.vue'));
type Request = ReturnType<typeof reportFields>['services'][number]['requests'][number];
const props = defineProps<{
  requests: Request[];
  notes: Record<string, string>;
  saved: Record<string, string>;
  busy: boolean;
}>();
const selected = defineModel<string | undefined>('selected');
const emit = defineEmits<{ update: [key: string, value: string] }>();
const mode = ref<'wysiwyg' | 'markdown'>('wysiwyg');
const menuOpen = ref(false);
const search = ref('');
const many = computed(() => props.requests.length > 1);
const index = computed(() =>
  Math.max(
    0,
    props.requests.findIndex((r) => r.srId === selected.value),
  ),
);
const current = computed(() => props.requests[index.value]);
const options = computed(() => {
  const term = search.value.trim().toLowerCase();
  return props.requests.filter((r) => (r.srNo + ' ' + r.title).toLowerCase().includes(term));
});
const focusIndex = ref(0);
const emptyKey = ref('');
interface TextEditor {
  focus(): void;
  format(command: string): void;
  insertImage(url: string): void;
}
const editors: (TextEditor | null)[] = [];
const images = inject(planImagesKey)!;
const { uploading } = images;
const fileInput = ref<HTMLInputElement>();
const imageIndex = ref(0);
function pickImages(index: number) {
  imageIndex.value = index;
  fileInput.value?.click();
}
function imageInserter(index: number) {
  const editor = editors[index];
  return (url: string) => {
    if (!editor || editor !== editors[index]) return;
    editor.focus();
    editor.insertImage(url);
  };
}
function chooseImages(event: Event) {
  const input = event.target as HTMLInputElement;
  void images.add(Array.from(input.files || []), imageInserter(imageIndex.value));
  input.value = '';
}
function assignEditor(el: unknown, i: number) {
  editors[i] = el as TextEditor | null;
}
function select(request: Request) {
  if (props.busy) return;
  selected.value = request.srId;
  focusIndex.value = 0;
  emptyKey.value = '';
}
const changed = (field: ReportField) =>
  field.imagesChanged || (props.notes[field.key] || '') !== (props.saved[field.key] || '');
function update(field: ReportField, text: string) {
  emptyKey.value = !text && field.original ? field.key : '';
  emit('update', field.key, text === field.original ? '' : text);
}
function clearEmpty(event: FocusEvent, field: ReportField) {
  if (
    emptyKey.value === field.key &&
    !(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node | null)
  )
    emptyKey.value = '';
}
function restore(field: ReportField, i: number) {
  emptyKey.value = '';
  emit('update', field.key, '');
  editors[i]?.focus();
}
const tools = [
  { command: 'bold', label: '굵게', icon: 'format_bold' },
  { command: 'italic', label: '기울임', icon: 'format_italic' },
  { command: 'strike', label: '취소선', icon: 'strikethrough_s' },
  { command: 'bulletList', label: '글머리표 목록', icon: 'format_list_bulleted', divide: true },
  { command: 'orderedList', label: '번호 목록', icon: 'format_list_numbered' },
  { command: 'blockQuote', label: '인용', icon: 'format_quote', divide: true },
  { command: 'code', label: '코드', icon: 'code' },
];
</script>

<style scoped lang="scss">
.plan-content {
  min-width: 0;
}
.request-row,
.request-heading,
.request-pager,
.entry-label,
.format-row,
.format-tools,
.mode {
  display: flex;
  align-items: center;
}
.request-row,
.format-row {
  justify-content: space-between;
  gap: 12px;
}
.request-row {
  margin-bottom: 12px;
  min-height: 32px;
}
.request-heading {
  gap: 12px;
  min-width: 0;
  margin: 0;
  padding: 0;
  font-size: 16px;
  line-height: 1.5;
  font-weight: 650;
  color: var(--bo-text);
  text-align: left;
  border: 0;
  background: none;
  border-radius: var(--bo-control-radius);
}
button.request-heading {
  min-height: 36px;
  cursor: pointer;
  &:hover {
    color: var(--bo-accent-ink);
  }
}
.request-title {
  overflow-wrap: anywhere;
  text-wrap: pretty;
}
.request-number {
  color: var(--bo-accent-ink);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
.request-heading .q-icon,
.request-pager {
  color: var(--bo-muted);
}
.request-list {
  min-width: min(92vw, 340px);
  overflow-wrap: anywhere;
  padding-block: 4px;
}
.request-pager {
  flex: none;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  span {
    margin-right: 8px;
  }
}
.result-status {
  display: flex;
  gap: 4px 12px;
  align-items: baseline;
  flex-wrap: wrap;
  margin: -4px 0 14px;
  font-size: 13px;
  color: var(--bo-secondary);
  overflow-wrap: anywhere;
  strong {
    color: var(--bo-text);
  }
}
@container (min-width: 590px) {
  .comparison {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    .summary,
    .format-row {
      grid-column: 1 / -1;
    }
    .after {
      border-left: 1px solid var(--bo-border);
    }
  }
}
.writing-area {
  border: 1px solid var(--bo-border-strong);
  border-radius: var(--bo-control-radius);
  background: var(--bo-surface);
  &:focus-within {
    border-color: var(--q-primary);
  }
}
.format-row {
  min-height: 44px;
  padding: 6px 12px;
  background: var(--bo-surface-subtle);
  border-bottom: 1px solid var(--bo-border);
  border-radius: inherit;
  border-bottom-left-radius: 0;
  border-bottom-right-radius: 0;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.format-tools {
  color: var(--bo-secondary);
  gap: 2px;
}
.format-tools,
.request-pager {
  .q-btn {
    width: 32px;
    height: 32px;
    min-height: 32px;
    font-size: 13px;
  }
  :deep(.q-icon) {
    font-size: 20px;
  }
}
.separator {
  height: 16px;
  border-left: 1px solid var(--bo-border-strong);
  margin-inline: 6px;
}
.compact-mode {
  display: none;
  border: 1px solid var(--bo-border-strong);
  border-radius: var(--bo-control-radius);
  color: var(--bo-secondary);
  background: var(--bo-surface);
  font-weight: 650;
  font-size: 12px;
  min-height: 32px;
  padding: 0 8px;
  cursor: pointer;
  &[aria-pressed='true'] {
    color: var(--bo-accent-ink);
    border-color: var(--q-primary);
    background: var(--bo-accent-soft);
  }
}
.mode {
  gap: 2px;
  border-radius: var(--bo-control-radius);
  padding: 2px;
  border: 1px solid var(--bo-border);
  background: var(--bo-surface);
  button {
    border: 0;
    background: transparent;
    color: var(--bo-muted);
    font-size: 12px;
    cursor: pointer;
    min-height: 26px;
    padding: 0 10px;
    border-radius: 5px;
    &[aria-pressed='true'] {
      background: var(--bo-accent-soft);
      color: var(--bo-accent-ink);
      font-weight: 650;
    }
  }
}
.entry {
  padding: 10px 16px 0;
  scroll-margin-top: 160px;
  & + .entry {
    border-top: 1px solid var(--bo-border);
  }
}
.entry-label {
  min-height: 28px;
  flex-wrap: wrap;
  font-size: 13px;
  font-weight: 650;
  gap: 6px;
  color: var(--bo-secondary);
  button {
    padding: 0;
    background: transparent;
    color: inherit;
    border: none;
    font: inherit;
    cursor: text;
  }
  .restore,
  .add-image {
    margin-left: auto;
    color: var(--bo-accent-ink);
    display: inline-flex;
    align-items: center;
    gap: 4px;
    font-size: 12px;
    min-height: 28px;
    cursor: pointer;
    &:hover {
      text-decoration: underline;
    }
    &:disabled {
      cursor: wait;
    }
  }
  .add-image + .restore {
    margin-left: 6px;
  }
}
.entry.active .entry-label {
  color: var(--bo-accent-ink);
}
.edited {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--q-primary);
}
.markdown-editor-shell {
  min-height: 48px;
  :deep(.toastui-editor-defaultUI) {
    border: 0;
    background-color: transparent;
  }
  :deep(.toastui-editor-toolbar),
  :deep(.toastui-editor-mode-switch) {
    display: none;
  }
  :deep(.toastui-editor .ProseMirror) {
    padding: 2px 0 16px;
    min-height: 48px;
    line-height: 1.65;
    color: var(--bo-text);
    caret-color: var(--q-primary);
    overflow-wrap: anywhere;
    scroll-margin-block: 160px 48px;
  }
  :deep(.ProseMirror.editor-is-empty)::before {
    left: 0;
    right: 0;
    color: var(--bo-muted);
  }
}
:is(.detail, .before, .after) .markdown-editor-shell,
:is(.detail, .before, .after) :deep(.toastui-editor .ProseMirror) {
  min-height: 100px;
}
:is(.detail, .before, .after) :deep(.toastui-editor-contents img[src]) {
  display: block;
  max-width: 100%;
  max-height: 420px;
  height: auto;
  object-fit: contain;
  object-position: left;
  cursor: pointer;
  margin: 6px 0;
  &:hover,
  &:focus-visible {
    outline: 2px solid var(--q-primary);
    outline-offset: 2px;
  }
}
@container (max-width: 560px) {
  .request-row {
    position: relative;
    align-items: flex-start;
    gap: 8px;
  }
  .request-pager {
    position: absolute;
    right: 0;
    top: 0;
  }
  .request-heading {
    display: grid;
    width: 100%;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 4px;
  }
  .request-number {
    grid-column: 1/-1;
  }
  button.request-heading .request-number {
    line-height: 32px;
    padding-right: 120px;
  }
  .request-title {
    font-size: 15px;
    word-break: keep-all;
  }
  .format-row {
    padding-inline: 8px;
  }
  .format-tools {
    flex-wrap: wrap;
    gap: 0;
  }
  .entry {
    padding-inline: 12px;
  }
  .mode {
    margin-left: auto;
  }
}
@container (max-width: 440px) {
  .mode {
    display: none;
  }
  .compact-mode {
    display: block;
  }
  .format-row {
    flex-wrap: nowrap;
    gap: 4px;
  }
  .format-tools {
    flex: 1;
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
  }
  .separator {
    display: none;
  }
  .format-tools .q-btn {
    min-width: 0;
    width: 100%;
    padding: 0;
    border-radius: 6px;
  }
}
</style>
