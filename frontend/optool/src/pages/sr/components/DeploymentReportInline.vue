<template>
  <template v-for="(part, index) in parts" :key="index">
    <template v-if="typeof part === 'string'">{{ part }}</template>
    <button
      v-else-if="draft.fields[part.key]?.name === 'workers'"
      class="inline-field worker-field"
      type="button"
      :class="{ changed: (draft.notes[part.key] || '') !== (draft.saved[part.key] || '') }"
      :data-field="part.key"
      :aria-label="draft.fields[part.key]?.title + ' 선택'"
      aria-haspopup="dialog"
      title="작업자 선택"
      :disabled="draft.busy"
      @click="draft.chooseWorkers(part.key)"
    >
      {{ value(part.key) || part.fallback || '작업자 선택' }}
    </button>
    <span
      v-else-if="draft.fields[part.key]"
      class="inline-field"
      :class="{
        compact: compact || draft.fields[part.key]?.name === 'slot',
        date: part.key === 'date',
        changed: (draft.notes[part.key] || '') !== (draft.saved[part.key] || ''),
        unfilled: !value(part.key),
      }"
      :data-field="part.key"
      :title="draft.fields[part.key]?.title"
    >
      <span v-if="part.prefix && showReportPrefix(part.prefix, value(part.key))" class="prefix">{{
        part.prefix
      }}</span>
      <span class="measure" aria-hidden="true" @click="resize(part.key, $event)">
        <DeploymentReportMarkdown
          v-if="
            active?.key !== part.key &&
            value(part.key) &&
            (draft.fields[part.key]?.name === 'summary' ||
              allowsReportImages(draft.fields[part.key]?.name))
          "
          :text="value(part.key)"
          :allow-images="allowsReportImages(draft.fields[part.key]?.name)"
        />
        <template v-else>{{ display(part) }}</template>
      </span>
      <input
        v-if="part.key === 'date'"
        type="date"
        :value="value(part.key)"
        :aria-label="label(part.key)"
        :disabled="draft.busy"
        @focus="start(part.key)"
        @input="input(part.key, $event)"
        @blur="finish"
        @keydown.esc="cancel"
      />
      <textarea
        v-else
        :value="value(part.key)"
        :aria-label="label(part.key)"
        :disabled="draft.busy"
        :placeholder="draft.fields[part.key]?.placeholder"
        :spellcheck="false"
        rows="1"
        maxlength="5000"
        :readonly="images.uploading.value"
        @paste="paste(part.key, $event)"
        @focus="start(part.key)"
        @input="input(part.key, $event)"
        @blur="finish"
        @keydown.esc="cancel"
      />
    </span>
    <DeploymentLinkedImages
      v-if="
        typeof part !== 'string' &&
        (draft.fields[part.key]?.name === 'before' || draft.fields[part.key]?.name === 'after')
      "
      :key="part.key"
      :field="draft.fields[part.key]!"
      :busy="draft.busy"
      inline
      @add="addFiles(part.key, $event)"
    />
  </template>
</template>

<script setup lang="ts">
import { inject, ref } from 'vue';
import { isPlanImage, planImagesKey, resizeInlineImage } from './deploymentPlanImages';
import DeploymentReportMarkdown from './DeploymentReportMarkdown.vue';
import DeploymentLinkedImages from './DeploymentLinkedImages.vue';
import type { ReportPart } from 'src/services/srDeployments';
import { allowsReportImages, showReportPrefix, type ReportDraft } from './deploymentReportFields';

const props = defineProps<{ parts: ReportPart[]; draft: ReportDraft; compact?: boolean }>();
const images = inject(planImagesKey)!;
// While typing, keep the raw value (including an empty string) separate from the default.
const active = ref<{ key: string; text: string; previous: string }>();
const label = (key: string) => props.draft.fields[key]?.title + ' 수정';
function value(key: string) {
  if (active.value?.key === key) return active.value.text;
  return props.draft.notes[key] || props.draft.fields[key]?.original || '';
}
function display(part: Exclude<ReportPart, string>) {
  const text = value(part.key);
  if (!text) return part.fallback || props.draft.fields[part.key]?.placeholder;
  if (part.key === 'date') return text.replaceAll('-', '.') + '.';
  // Leave room for the caret after a final line break.
  return text.endsWith('\n') ? text + '\u200b' : text;
}
function start(key: string) {
  active.value = { key, text: value(key), previous: props.draft.notes[key] || '' };
}
function input(key: string, event: Event) {
  const text = (event.target as HTMLInputElement | HTMLTextAreaElement).value;
  if (active.value?.key === key) active.value.text = text;
  props.draft.update(key, text === props.draft.fields[key]?.original ? '' : text);
}
function resize(key: string, event: MouseEvent) {
  const target = event.target;
  if (!(target instanceof HTMLImageElement) || props.draft.busy || images.uploading.value) return;
  const url = target.getAttribute('src') || '';
  if (!isPlanImage(url) || !allowsReportImages(props.draft.fields[key]?.name)) return;
  const container = event.currentTarget as HTMLElement;
  const siblings = Array.from(container.querySelectorAll('img')).filter(
    (img) => img.getAttribute('src') === url,
  );
  const index = siblings.indexOf(target);
  const text = value(key);
  function edit(width: number | null | 'remove') {
    if (text !== value(key)) return;
    const result = resizeInlineImage(text, url, index, width);
    const next = width === 'remove' ? result.trimEnd() : result;
    props.draft.update(key, next === props.draft.fields[key]?.original ? '' : next);
  }
  images.sizing.value = {
    url,
    apply: edit,
    remove: () => edit('remove'),
  };
}
function addFiles(key: string, files: File[]) {
  let text = value(key);
  void images.add(files, (url) => {
    text += (text ? '\n\n' : '') + '![](' + url + ')';
    props.draft.update(key, text);
  });
}
function paste(key: string, event: ClipboardEvent) {
  if (!allowsReportImages(props.draft.fields[key]?.name)) return;
  const target = event.target as HTMLTextAreaElement;
  let start = target.selectionStart;
  let end = target.selectionEnd;
  images.paste(event, (url) => {
    const image = '![](' + url + ')';
    target.setRangeText(image, start, end, 'end');
    start += image.length;
    end = start;
    target.dispatchEvent(new Event('input', { bubbles: true }));
  });
}
function finish() {
  active.value = undefined;
}
function cancel(event: KeyboardEvent) {
  if (event.isComposing || !active.value) return;
  event.preventDefault();
  props.draft.update(active.value.key, active.value.previous);
  (event.target as HTMLElement).blur();
}
</script>

<style scoped>
/* The underlying text sizes the field exactly like a printed line. The native
   control always receives the first click, including caret placement and IME. */
.inline-field {
  position: relative;
  display: inline-block;
  vertical-align: top;
  width: 100%;
  min-width: 2em;
  max-width: 100%;
  white-space: pre-wrap;
  border-radius: 2px;
}
.worker-field {
  border: 0;
  padding: 0;
  background: transparent;
  cursor: pointer;
  color: inherit;
  font: inherit;
  text-align: inherit;
}
.compact {
  width: auto;
}
.inline-field:has(> .prefix) {
  display: inline-grid;
  grid-template-columns: auto minmax(0, 1fr);
}
.prefix ~ textarea {
  grid-column: 2;
}
.unfilled {
  color: #697587;
}
.changed {
  background: #f0f6ff;
}
.inline-field:hover {
  background: #eef5ff;
  outline: 1px solid #a3bde3;
  outline-offset: 2px;
}
.inline-field:focus-within {
  background: #fff;
  color: #14181d;
  outline: 2px solid #2864b6;
  outline-offset: 2px;
  z-index: 1;
}
.inline-field:focus-within .measure {
  visibility: hidden;
}
.measure :deep(img) {
  position: relative;
  z-index: 1;
  cursor: pointer;
}
.measure :deep(img:hover) {
  outline: 2px solid var(--q-primary);
  outline-offset: 2px;
}
.inline-field input,
.inline-field textarea {
  display: block;
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  min-width: 0;
  padding: 0;
  margin: 0;
  border: 0;
  outline: none;
  border-radius: 0;
  background: transparent;
  font: inherit;
  color: inherit;
  text-align: inherit;
  letter-spacing: inherit;
  word-break: inherit;
  overflow-wrap: inherit;
  white-space: pre-wrap;
  overflow: hidden;
  resize: none;
  opacity: 0;
  cursor: text;
  caret-color: #174eac;
  scroll-margin-block: 148px 48px;
}
.inline-field :is(input, textarea):focus {
  opacity: 1;
}
.date:focus-within {
  min-width: 10em;
}
.date input {
  cursor: pointer;
}
</style>
