<template>
  <div class="my-work-list" :aria-busy="loading">
    <div v-if="errors.length" class="my-work-notice" role="status">
      <span>{{ errors.join(' · ') }} 목록을 불러오지 못했습니다.</span>
      <q-btn flat dense no-caps color="primary" label="다시 불러오기" :loading="loading" @click="$emit('retry')" />
    </div>
    <div v-if="loading" class="my-work-empty" role="status">내 일감을 불러오는 중입니다.</div>
    <div v-if="items.length || $slots.filters" class="my-work-toolbar">
      <div v-if="items.length" class="my-work-summary" role="group" aria-label="내 일감 마감일 필터">
        <button v-for="option in options" :key="option.id" type="button" :aria-pressed="deadline === option.id"
          :disabled="!option.count" :class="'scope-' + option.id" @click="deadline = option.id">
          {{ option.label }} <strong>{{ option.count }}</strong>
        </button>
      </div>
      <slot name="filters" />
    </div>
    <p v-if="!loading && !errors.length && !items.length" class="my-work-empty" role="status">{{ filtered ? '선택한 프로젝트에 담당 중인 미완료 일감이 없습니다.' : '담당 중인 미완료 일감이 없습니다.' }}</p>
    <ul v-if="visibleItems.length" class="my-work-rows">
      <li v-for="item in visibleItems" :key="item.id">
        <button type="button" class="my-work-row" :class="`my-work-row--${item.urgency}`" @click="$emit('open', item)">
          <span class="my-work-copy">
            <span class="my-work-reference">
              <span class="my-work-key">{{ item.key }}</span>
              <span class="my-work-context" :title="item.context">{{ item.context }}</span>
            </span>
            <span class="my-work-title" :title="item.context + ' · ' + item.title">{{ item.title }}</span>
          </span>
          <span class="my-work-deadline">
            <span class="my-work-deadline-label">
              <q-icon v-if="item.urgency === 'overdue'" name="error_outline" size="16px" aria-hidden="true" />
              <q-icon v-else-if="item.urgency === 'today'" name="schedule" size="16px" aria-hidden="true" />
              {{ item.deadlineLabel }}
            </span>
            <time v-if="item.dueDate" :datetime="item.dueDate" class="my-work-due-date">마감 {{ item.dueDate.replaceAll('-', '.') }}</time>
          </span>
          <span class="my-work-status">
            <q-icon :name="item.status === 'IN_PROGRESS' ? 'timelapse' : item.status === 'ON_HOLD' ? 'pause_circle_outline' : 'radio_button_unchecked'"
              size="15px" :class="{ working: item.status === 'IN_PROGRESS' }" aria-hidden="true" />{{ item.kind === 'issue' ? STATUS_LABEL[item.issue.status] : SR_STATUS_LABEL[item.sr.status] }}</span>
        </button>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { STATUS_LABEL } from 'src/services/pm/issue'
import { SR_STATUS_LABEL } from 'src/services/sr'
import type { MyWorkItem } from 'src/utils/myWork'

const props = defineProps<{ items: MyWorkItem[]; loading: boolean; errors: string[]; filtered?: boolean }>()
defineEmits<{ open: [item: MyWorkItem]; retry: [] }>()
type Scope = 'all' | 'overdue' | 'today'
const deadline = ref<Scope>('all')
const options = computed(() => [
  { id: 'all', label: props.loading || props.errors.length ? '불러온 일감' : '전체', count: props.items.length },
  { id: 'overdue', label: '지연', count: props.items.filter(item => item.urgency === 'overdue').length },
  { id: 'today', label: '오늘 마감', count: props.items.filter(item => item.urgency === 'today').length },
] as const)
const visibleItems = computed(() => deadline.value === 'all'
  ? props.items : props.items.filter(item => item.urgency === deadline.value))
watch(visibleItems, items => { if (!items.length) deadline.value = 'all' })
</script>

<style scoped>
.my-work-list { container-type: inline-size; }
.my-work-toolbar { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 8px 16px; position: sticky; top: 0; z-index: 1; padding: 0 0 10px; background: var(--bo-surface); }
.my-work-summary { display: flex; flex: 1; flex-wrap: wrap; align-items: center; gap: 4px; }
.my-work-summary button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 10px;
  background: transparent;
  color: var(--bo-secondary);
  border: 0;
  border-radius: 6px;
  font: inherit;
  font-size: 13px;
  font-weight: 550;
  cursor: pointer;
}
.my-work-summary button:disabled { color: var(--bo-muted); cursor: default; }
.my-work-summary button:enabled:hover { background: var(--bo-surface-subtle); }
.my-work-summary button[aria-pressed="true"] { color: var(--bo-accent-ink); background: var(--bo-accent-soft); font-weight: 650; }
.my-work-summary strong { font-variant-numeric: tabular-nums; }
.my-work-summary .scope-overdue:enabled strong { color: var(--bo-danger); }
.my-work-summary .scope-today:enabled strong { color: var(--bo-warning); }
.my-work-rows { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--bo-border); }
.my-work-row { display: grid; grid-template-columns: minmax(0, 1fr) 108px 84px; align-items: center; gap: 16px; width: 100%; padding: 10px 6px; border: 0; border-bottom: 1px solid var(--bo-border); background: transparent; color: var(--bo-text); font: inherit; text-align: left; cursor: pointer; }
.my-work-row:hover { background: var(--bo-surface-subtle); }
.my-work-row:focus-visible { outline: 2px solid var(--bo-accent-ink); outline-offset: -2px; }
.my-work-copy { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.my-work-reference { display: flex; flex-wrap: wrap; gap: 4px 10px; font-size: 12px; line-height: 1.5; }
.my-work-key { color: var(--bo-accent-ink); font-weight: 600; overflow-wrap: anywhere; }
.my-work-context { color: var(--bo-muted); overflow-wrap: anywhere; }
.my-work-title { font-size: 14px; font-weight: 550; line-height: 1.5; overflow-wrap: anywhere; }
.my-work-deadline { display: flex; flex-direction: column; gap: 4px; color: var(--bo-muted); font-size: 12px; line-height: 1.5; font-variant-numeric: tabular-nums; }
.my-work-deadline-label { display: flex; align-items: center; gap: 4px; }
.my-work-row--overdue .my-work-deadline-label { color: var(--bo-danger); font-weight: 600; }
.my-work-row--today .my-work-deadline-label { color: var(--bo-warning); font-weight: 600; }
.my-work-status .working { color: var(--bo-accent-ink); }
.my-work-status { display: inline-flex; gap: 5px; align-items: center; justify-content: flex-end; color: var(--bo-secondary); font-size: 12px; line-height: 1.5; text-align: right; }
.my-work-empty { margin: 0; padding: 20px 12px; color: var(--bo-muted); font-size: 13px; text-align: center; }
.my-work-notice { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; color: var(--bo-muted); font-size: 12px; line-height: 1.5; }
@container (min-width: 590px) {
  .my-work-copy { flex-direction: row; align-items: center; gap: 14px; }
  .my-work-reference { flex: none; width: 100px; flex-flow: column nowrap; gap: 1px; }
  .my-work-context,
  .my-work-title { white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
}
@container (max-width: 480px) {
  .my-work-summary button { padding: 6px; }

  .my-work-toolbar { justify-content: flex-start; }
  .my-work-summary { flex-basis: 100%; order: 1; }
  .my-work-row { grid-template-columns: minmax(0, 1fr) auto; gap: 8px 12px; padding: 12px 8px; }
  .my-work-copy { grid-column: 1 / -1; }
  .my-work-deadline { flex-direction: row; flex-wrap: wrap; gap: 4px 10px; }
}
</style>
