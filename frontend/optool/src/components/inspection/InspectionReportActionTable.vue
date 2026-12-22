<template>
  <div class="action-summary" role="group" aria-label="조치 상태별 서버 수">
    <button
      v-for="item in summary"
      :key="item.key"
      type="button"
      :class="item.key"
      :aria-pressed="filter === item.key"
      :aria-controls="rows.length ? 'report-action-table' : undefined"
      :disabled="!item.count && filter !== item.key"
      @click="filter = item.key"
    >
      <span>{{ item.label }}</span>
      <strong>{{ item.count }}<small>대</small></strong>
    </button>
  </div>
  <table v-if="rows.length" id="report-action-table" aria-label="서버별 조치 내역">
    <thead>
      <tr>
        <th scope="col">서버 / IP</th>
        <th scope="col">조치 상태</th>
        <th scope="col">확인 사항</th>
        <th scope="col">조치 내역</th>
      </tr>
    </thead>
    <tbody>
      <tr
        v-for="{ server, actionStatus, reasons } in rows"
        :key="server.key"
        :class="{ filtered: filter !== 'all' && filter !== actionStatus }"
      >
        <td class="host">
          <button type="button" class="server-name" @click="emit('server', server)">
            {{ server.hostName }}
          </button>
          <span>{{ server.ip || 'IP 없음' }}</span>
        </td>
        <td>
          <InspectionReportAction
            view="status"
            :action="server.action"
            :host-name="server.hostName"
            :editable="editable"
            @edit="emit('action', { rowKey: server.key, hostName: server.hostName })"
          />
        </td>
        <td class="reason">
          <span class="mobile-label">확인 사항</span>
          <p v-for="(reason, index) in reasons" :key="index">{{ reason }}</p>
          <span v-if="!reasons.length">—</span>
        </td>
        <td class="details">
          <span class="mobile-label">조치 내역</span>
          <InspectionReportAction view="details" :action="server.action" :host-name="server.hostName" />
        </td>
      </tr>
    </tbody>
  </table>
  <p v-else class="no-actions">조치 대상 서버가 없습니다.</p>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { ReportActionTarget, ResourceServer } from 'src/services/inspectionReports';
import type { reportActionRows } from 'src/utils/inspectionReportResources';
import { resourceActionSummary, type ResourceActionStatus } from 'src/utils/inspectionResources';
import InspectionReportAction from './InspectionReportAction.vue';

const props = defineProps<{
  rows: ReturnType<typeof reportActionRows>;
  editable: boolean;
}>();
const emit = defineEmits<{ server: [server: ResourceServer]; action: [target: ReportActionTarget] }>();
const filter = ref<'all' | ResourceActionStatus>('all');
const summary = computed(() => resourceActionSummary(props.rows));
watch(summary, (items) => {
  if (!items.some((item) => item.key === filter.value && item.count)) filter.value = 'all';
});
</script>

<style scoped>
.action-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 16px 0 20px;
}
.action-summary button {
  --accent: #314e69;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 4px;
  background: transparent;
  border: 1px solid #dce3ec;
  border-radius: 8px;
  color: #52657a;
  padding: 12px 14px;
  font: inherit;
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
}
.action-summary .unregistered { --accent: #a23823; }
.action-summary .pending { --accent: #1d54af; }
.action-summary .resolved { --accent: #14634c; }
.action-summary strong {
  color: var(--accent);
  font-size: 21px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
.action-summary small {
  margin-left: 4px;
  font-size: 11px;
  font-weight: 500;
}
.action-summary button:disabled {
  cursor: default;
}
table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 12px;
  line-height: 1.65;
}
th {
  text-align: left;
  background: #f5f7fa;
  color: #52657a;
  font-size: 11px;
  font-weight: 600;
  padding: 10px;
}
th:first-child { width: 23%; }
th:nth-child(2) { width: 15%; }
th:nth-child(3) { width: 25%; }
td {
  padding: 14px 10px;
  vertical-align: top;
  overflow-wrap: anywhere;
  word-break: keep-all;
  border-bottom: 1px solid #e9edf2;
}
.server-name {
  display: block;
  max-width: 100%;
  text-align: left;
  color: #3b6384;
  font: inherit;
  font-weight: 650;
  border: 0;
  background: none;
  padding: 0;
  cursor: pointer;
  word-break: normal;
  overflow-wrap: anywhere;
}
.server-name:hover { text-decoration: underline; }
.host span, .no-actions, .mobile-label {
  color: #68798c;
  font-size: 11px;
}
.reason p {
  margin: 0;
  white-space: pre-wrap;
}
.mobile-label { display: none; }
@media screen {
  /* Filtering is a screen preference. Print always includes every snapshot row. */
  .filtered { display: none; }
  .action-summary button:enabled:hover,
  .action-summary button[aria-pressed='true'] {
    color: var(--accent);
    border-color: var(--accent);
    background: color-mix(in srgb, var(--accent) 6%, transparent);
  }
  .action-summary button[aria-pressed='true'] { font-weight: 650; }
  body.body--dark .action-summary button {
    --accent: #c5d8f0;
    color: #cbd5e1;
    border-color: #445468;
  }
  body.body--dark .action-summary .unregistered { --accent: #ffc7c0; }
  body.body--dark .action-summary .pending { --accent: #c2dcff; }
  body.body--dark .action-summary .resolved { --accent: #bcebd2; }
  body.body--dark th { background: #223047; color: #cbd5e1; }
  body.body--dark td { border-color: #334155; }
  body.body--dark .server-name { color: #a4ceff; }
  body.body--dark :is(.host span, .no-actions, .mobile-label) { color: #aebbd0; }
}
@media screen and (max-width: 1240px) {
  .action-summary button { flex-direction: column; }
}
@media screen and (max-width: 800px) {
  .action-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .action-summary button { flex-direction: row; padding: 8px 10px; }
  .action-summary strong { font-size: 17px; }
  thead { display: none; }
  tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: start;
    gap: 12px;
    border-bottom: 1px solid #e1e7ed;
    padding: 16px 0;
  }
  td { border: 0; padding: 0; min-width: 0; }
  td:nth-child(2) { max-width: 86px; }
  .reason, .details { grid-column: 1 / -1; }
  .mobile-label { display: block; margin-bottom: 3px; }
}
@media print {
  .action-summary {
    break-inside: avoid;
    break-after: avoid;
    gap: 6px;
    margin: 10px 0 14px;
  }
  .action-summary button {
    padding: 7px 10px;
    border-radius: 4px;
    font-size: 11px;
    opacity: 1;
  }
  .action-summary strong { font-size: 17px; }
  table { font-size: 11px; }
  thead { display: table-header-group; break-after: avoid; }
  tr { break-inside: avoid; }
  td, th { padding: 8px 7px; }
  .server-name { color: inherit; }
}
</style>
