<template>
  <span class="report-prose" v-html="html" />
</template>

<script setup lang="ts">
import { computed } from 'vue';
import DOMPurify from 'dompurify';
import { marked, Renderer } from 'marked';
import { isPlanImage, planImageWidth } from './deploymentPlanImages';

const props = defineProps<{ text: string; allowImages?: boolean }>();
const renderer = new Renderer();
// Only plan details and result comparisons accept editor uploads.
renderer.html = (value) =>
  value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
renderer.link = (_url, _title, label) => label;
renderer.image = (url, _title, label) => {
  if (!props.allowImages || !url || !isPlanImage(url)) return renderer.html(label || '');
  const alt = renderer.html(label || '세부사항 이미지').replaceAll('"', '&quot;');
  return '<img src="' + url + '" alt="' + alt + '">';
};
renderer.heading = (text) => '<p><strong>' + text + '</strong></p>';
const html = computed(() => {
  const clean = DOMPurify.sanitize(
    marked(props.text, { renderer, breaks: true, headerIds: false, mangle: false }),
    {
      ALLOWED_TAGS: [
        'p',
        'br',
        'strong',
        'em',
        'del',
        'ul',
        'ol',
        'li',
        'blockquote',
        'code',
        'pre',
        'hr',
        'img',
      ],
      ALLOWED_ATTR: ['start', 'src', 'alt'],
      RETURN_DOM: true,
    },
  ) as HTMLElement;
  // Scale the print height limit too, so portrait images shrink at the same rate.
  for (const image of clean.querySelectorAll('img')) {
    const width = planImageWidth(image.getAttribute('src') || '');
    if (width) {
      image.style.width = width + '%';
      image.style.maxHeight = width + 'mm';
    }
  }
  return clean.innerHTML;
});
</script>

<style scoped>
.report-prose {
  white-space: normal;
  overflow-wrap: anywhere;
}
.report-prose :deep(img) {
  display: block;
  max-width: 100%;
  max-height: 100mm;
  height: auto;
  object-fit: contain;
  object-position: left;
  margin: 0.3em 0;
  break-inside: avoid;
}
.report-prose :deep(:is(p, ul, ol, blockquote, pre)) {
  margin: 0;
  font: inherit;
}
.report-prose :deep(:is(ul, ol)) {
  padding-left: 1.45em;
}
.report-prose :deep(ul) {
  list-style-type: '-  ';
  padding-left: 0.85em;
}
.report-prose :deep(blockquote) {
  padding-left: 0.65em;
  border-left: 2px solid #9fa8b4;
}
.report-prose :deep(:is(pre, code)) {
  font-family: monospace;
  white-space: pre-wrap;
}
</style>
