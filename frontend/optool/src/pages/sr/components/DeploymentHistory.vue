<template>
  <div class="deployment-history">
    <div class="release-toolbar history-filters" role="search" aria-label="변경 이력 검색">
      <q-select
        v-model="type"
        :options="types"
        aria-label="변경 유형"
        class="history-type"
        dense
        outlined
        options-dense
      />
      <q-input
        v-model="query"
        placeholder="SR 번호, 변경 내용, 변경자 검색"
        aria-label="변경 이력 검색어"
        class="history-search"
        dense
        outlined
      >
        <template #prepend><q-icon name="search" size="19px" /></template>
        <template v-if="query" #append>
          <q-btn
            flat
            dense
            round
            size="sm"
            icon="close"
            aria-label="검색어 지우기"
            @click="query = ''"
          />
        </template>
      </q-input>
      <q-btn v-if="filtered" flat dense label="초기화" icon="restart_alt" @click="reset" />
      <span class="history-count" role="status">
        <template v-if="filtered">
          <span class="count-label">검색 결과 </span><strong>{{ count }}</strong
          >건 /
        </template>
        <span :class="{ 'count-label': filtered }">전체 </span>{{ history.length }}건
      </span>
    </div>
    <div v-if="!rows.length" class="empty">
      <b>{{ filtered ? '조건에 맞는 변경 이력이 없습니다.' : '아직 변경 이력이 없습니다.' }}</b>
      <q-btn v-if="filtered" flat label="전체 이력 보기" color="primary" @click="reset" />
    </div>
    <section v-for="[day, items] in days" :key="day" class="history-day">
      <h2>
        <time :datetime="day">{{ dayLabel(day) }}</time>
      </h2>
      <ol>
        <li v-for="item in items" :key="item.latest.id" class="history-row">
          <component
            :is="expandable(item) ? 'button' : 'div'"
            class="history-main"
            :type="expandable(item) ? 'button' : undefined"
            :aria-expanded="expandable(item) ? expanded.has(item.latest.id) : undefined"
            @click="expandable(item) && toggle(item.latest.id)"
          >
            <time :datetime="item.latest.at" :title="item.latest.at.slice(11, 19)">{{
              item.latest.at.slice(11, 16)
            }}</time>
            <q-icon class="event-icon" :class="tone(item)" :name="icon(item)" size="18px" />
            <span class="event-name" :class="{ danger: tone(item) === 'danger' }">{{
              item.action
            }}</span>
            <span class="event-detail">{{ item.summary }}</span>
            <span class="event-actor"
              ><span class="actor-label">변경자 </span>{{ item.latest.actor }}</span
            >
            <q-icon v-if="expandable(item)" class="disclosure" name="expand_more" size="19px" />
          </component>
          <ol v-if="expanded.has(item.latest.id)" class="entry-list" aria-label="세부 변경 이력">
            <li v-for="entry in item.entries" :key="entry.id">
              <template v-if="item.entries.length > 1">
                <time :datetime="entry.at">{{ entry.at.slice(11, 19) }}</time>
                <span class="entry-name">{{ entry.action }}</span>
              </template>
              <span class="entry-detail">{{ entry.lines.join('\n') }}</span>
            </li>
          </ol>
        </li>
      </ol>
    </section>
    <div v-if="rows.length > limit" class="history-more">
      <q-btn flat icon-right="expand_more" label="이전 이력 더보기" @click="limit += pageSize" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { DeploymentEvent } from 'src/services/srDeployments';
import { historyRows, historyTypes, type HistoryRow } from './deploymentHistory';

const props = defineProps<{ history: DeploymentEvent[] }>();
const all = '전체 유형';
const types = [all, ...historyTypes];
const type = ref(all);
const query = ref('');
const pageSize = 30;
const limit = ref(pageSize);
const expanded = ref(new Set<number>());
const filtered = computed(() => type.value !== all || !!query.value.trim());
const rows = computed(() =>
  historyRows(props.history, type.value === all ? '' : type.value, query.value),
);
const count = computed(() => rows.value.reduce((n, item) => n + item.entries.length, 0));
const days = computed(() => {
  const groups = new Map<string, HistoryRow[]>();
  for (const item of rows.value.slice(0, limit.value)) {
    const day = item.latest.day;
    if (!groups.has(day)) groups.set(day, []);
    groups.get(day)!.push(item);
  }
  return groups;
});

watch([query, type], () => {
  limit.value = pageSize;
  expanded.value.clear();
});
function reset() {
  query.value = '';
  type.value = all;
}
function dayLabel(day: string) {
  const date = new Date(day + 'T00:00:00Z');
  return (
    date.getUTCFullYear() +
    '년 ' +
    (date.getUTCMonth() + 1) +
    '월 ' +
    date.getUTCDate() +
    '일 (' +
    '일월화수목금토'.charAt(date.getUTCDay()) +
    ')'
  );
}
const expandable = (item: HistoryRow) =>
  item.entries.length > 1 || item.latest.lines.length > 1 || item.latest.lines[0] !== item.summary;
function toggle(id: number) {
  if (expanded.value.has(id)) expanded.value.delete(id);
  else expanded.value.add(id);
}
function tone({ action }: HistoryRow) {
  if (/실패|회차 취소/.test(action)) return 'danger';
  if (/확정|^배포 반영|처리 완료/.test(action)) return 'success';
  return '';
}
function icon(item: HistoryRow) {
  if (tone(item) === 'danger') return 'error_outline';
  if (tone(item) === 'success') return 'check_circle_outline';
  if (item.action.includes('해제')) return 'link_off';
  switch (item.latest.type) {
    case '회차·일정':
      return 'event';
    case '작업 문서':
      return 'link';
    case '배포 대상':
      return /이동|이월/.test(item.action) ? 'redo' : 'list_alt';
    case 'SR 처리':
      return 'fact_check';
    default:
      return 'description';
  }
}
</script>

<style scoped lang="scss">
.deployment-history {
  padding-bottom: 14px;
  font-size: 13px;
  line-height: 1.55;
  font-variant-numeric: tabular-nums;
}
.history-type {
  width: 146px;
}
.history-search {
  width: min(320px, 42%);
}
.history-count {
  margin-left: auto;
  color: var(--dep-muted);
  strong {
    color: var(--bo-text);
  }
}
.history-day {
  padding: 0 var(--dep-pad);
  h2 {
    display: flex;
    gap: 14px;
    align-items: center;
    margin: 4px 0;
    font-size: 14px;
    font-weight: 680;
    line-height: 26px;
    letter-spacing: -0.2px;
  }
  h2::after {
    content: '';
    flex: 1;
    height: 1px;
    background-color: var(--dep-line);
  }
  ol {
    margin: 0;
    padding: 0;
    list-style: none;
  }
}
.history-day + .history-day {
  margin-top: 14px;
}
.history-row {
  position: relative;
}
.history-row:not(:last-child)::after {
  position: absolute;
  pointer-events: none;
  content: '';
  left: 74px;
  top: 37px;
  bottom: -10px;
  width: 1px;
  background: var(--dep-line);
}
.history-main {
  display: grid;
  grid-template-columns: 51px 20px 148px minmax(0, 1fr) minmax(74px, 12%) 20px;
  align-items: baseline;
  column-gap: 13px;
  padding: 13px 8px;
  margin-inline: -8px;
  text-align: start;
  overflow-wrap: anywhere;
  width: calc(100% + 16px);
  color: inherit;
  font: inherit;
  line-height: 21px;
  border: none;
  background: transparent;
}
button.history-main {
  cursor: pointer;
  border-radius: 6px;
  &:hover {
    background: var(--bo-surface-subtle);
  }
}
time,
.event-actor,
.event-icon,
.disclosure {
  color: var(--dep-muted);
}
h2 time {
  color: var(--bo-text);
}
.event-name {
  font-size: 14px;
  font-weight: 620;
  letter-spacing: -0.15px;
}
.event-icon,
.disclosure {
  justify-self: center;
  align-self: start;
  margin-top: 1px;
}
.event-detail,
.entry-detail {
  color: var(--bo-secondary);
  white-space: pre-line;
}
.event-actor {
  text-align: right;
}
.actor-label {
  position: absolute;
  clip-path: inset(50%);
  width: 1px;
  height: 1px;
  overflow: hidden;
}
.success {
  color: var(--bo-success);
}
.danger {
  color: var(--bo-danger);
}
.disclosure {
  transition: transform 160ms ease-out;
}
[aria-expanded='true'] .disclosure {
  transform: rotate(180deg);
}
.history-day .entry-list {
  margin: 0 0 8px 97px;
  padding: 5px 15px;
  background: var(--bo-surface-subtle);
  border-radius: 7px;
  li {
    display: flex;
    gap: 12px;
    padding: 8px 0;
    overflow-wrap: anywhere;
  }
  li + li {
    border-top: 1px solid var(--dep-line);
  }
  time {
    flex: none;
  }
  .entry-name {
    flex: 0 0 135px;
    font-weight: 600;
  }
  .entry-detail {
    line-height: 1.8;
    min-width: 0;
  }
}
.history-more {
  text-align: center;
  margin-top: 8px;
}
@media (max-width: 1120px) {
  .history-main {
    grid-template-columns: 51px 20px 144px minmax(0, 1fr) 88px 20px;
  }
}
@media (max-width: 850px) {
  .history-search {
    flex: 1;
  }
  .history-main {
    grid-template-columns: 51px 20px minmax(0, 1fr) minmax(70px, 24%) 20px;
    row-gap: 3px;
  }
  .event-detail {
    grid-area: 2 / 3 / 3 / -1;
  }
  .history-day .entry-list li {
    flex-wrap: wrap;
    row-gap: 3px;
  }
  .history-day .entry-list .entry-detail {
    flex-basis: 100%;
  }
}
@media (max-width: 630px) {
  .count-label {
    display: none;
  }
  .history-search {
    order: -1;
    flex: 1 0 100%;
  }
  .history-type {
    width: 119px;
  }
  .history-count {
    font-size: 12px;
  }
  .history-main {
    grid-template-columns: 19px minmax(0, 1fr) auto 18px;
    column-gap: 8px;
    padding-block: 11px;
  }
  .event-icon {
    grid-area: 1 / 1;
  }
  .event-name {
    grid-area: 1 / 2 / 2 / 4;
  }
  .event-detail {
    grid-area: 2 / 2 / 3 / -1;
  }
  .disclosure {
    grid-area: 1 / 4;
  }
  .event-actor,
  .history-main time {
    font-size: 12px;
  }
  .event-actor {
    grid-area: 3 / 2;
    text-align: left;
  }
  .event-actor .actor-label {
    position: static;
    clip-path: none;
  }
  .history-main time {
    grid-area: 3 / 3 / 4 / -1;
  }
  .history-row:not(:last-child)::after {
    left: 9px;
    top: 35px;
    bottom: -8px;
  }
  .history-day .entry-list {
    margin-left: 27px;
    padding-inline: 10px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .disclosure {
    transition: none;
  }
}
</style>
