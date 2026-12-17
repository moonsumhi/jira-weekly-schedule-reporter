<template>
  <span v-if="preview || tags.length" class="issue-tags" :class="{ compact }">
    <span v-if="!tags.length" class="tag-hint">설명에 #인증서 #서버점검 등을 입력하면 태그로 묶입니다.</span>
    <template v-for="tag in visible" :key="tag">
      <span v-if="preview" class="issue-tag">#{{ tag }}</span>
      <button v-else type="button" class="issue-tag" :title="'#' + tag + ' 이슈 모아보기'"
        @click.stop="emit('select', tag)" @keydown.enter.stop @keyup.enter.stop @keydown.space.stop @keyup.space.stop>#{{ tag }}</button>
    </template>
    <span v-if="visible.length < tags.length" class="tag-hint"
      :title="tags.slice(visible.length).map(tag => '#' + tag).join(' ')">+{{ tags.length - visible.length }}</span>
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { extractIssueTags } from 'src/utils/pm/issueTags'

const props = defineProps<{
  description?: string | null
  indexed?: string[] | undefined
  preview?: boolean
  compact?: boolean
}>()
const emit = defineEmits<{ select: [tag: string] }>()
const tags = computed(() => props.indexed ?? extractIssueTags(props.description))
const visible = computed(() => props.compact ? tags.value.slice(0, 2) : tags.value)
</script>

<style scoped>
.issue-tags { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 6px; min-width: 0; }
.tag-hint { color: var(--bo-muted); font-size: 12px; line-height: 1.6; word-break: keep-all; }
.issue-tag {
  font: inherit;
  font-size: 13px;
  font-weight: 550;
  line-height: 20px;
  color: var(--bo-accent-ink);
  background: var(--bo-accent-soft);
  padding: 2px 7px;
  border: 0;
  border-radius: 5px;
  max-width: 100%;
  overflow-wrap: anywhere;
}
button.issue-tag { cursor: pointer; }
button.issue-tag:hover { text-decoration: underline; text-underline-offset: 3px; }
button.issue-tag:focus-visible { outline: 2px solid var(--bo-accent-ink); outline-offset: 1px; }
.compact { display: inline-flex; vertical-align: middle; gap: 2px 8px; }
.compact .issue-tag {
  background: transparent;
  padding: 0;
  font-size: 12px;
  max-width: min(100%, 16ch);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
