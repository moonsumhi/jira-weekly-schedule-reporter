<template>
  <button
    v-if="status"
    type="button"
    :class="['action-status', status]"
    :disabled="busy"
    :aria-label="`${row.name} ${actionStates[status].label} · ${canWrite ? '조치 상태 변경' : '조치 내역 열기'}`"
    :aria-haspopup="canWrite ? 'true' : undefined"
    @click="!canWrite && emit('open')"
  >
    <q-spinner v-if="saving" size="15px" />
    <q-icon v-else :name="actionStates[status].icon" size="15px" />
    {{ actionStates[status].label }}
    <q-icon :name="canWrite ? 'expand_more' : 'chevron_right'" size="15px" />
    <q-popup-proxy v-if="canWrite" cover transition-show="scale" transition-hide="scale">
      <q-card flat>
        <q-list dense padding class="action-menu" aria-label="조치 상태 변경">
          <q-item-label header class="text-caption q-pb-xs">조치 상태 변경</q-item-label>
          <q-item
            v-for="(option, key) in actionStates"
            :key="key"
            v-close-popup
            clickable
            :active="status === key"
            :disable="busy"
            role="menuitemradio"
            :aria-checked="status === key"
            @click="status !== key && emit('change', key)"
          >
            <q-item-section>
              <span :class="['action-status', key]">
                <q-icon :name="option.icon" size="15px" />
                {{ option.label }}
              </span>
            </q-item-section>
            <q-item-section side>
              <q-icon v-if="status === key" name="check" size="17px" color="primary" />
            </q-item-section>
          </q-item>
          <q-separator spaced />
          <q-item v-close-popup clickable @click="emit('open')">
            <q-item-section>조치 내역 보기</q-item-section>
            <q-item-section side><q-icon name="chevron_right" size="17px" /></q-item-section>
          </q-item>
        </q-list>
      </q-card>
    </q-popup-proxy>
  </button>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { actionStates, type ResourceActionStatus, type ResourceResultRow } from 'src/utils/inspectionResources';

const props = defineProps<{
  row: ResourceResultRow;
  canWrite: boolean;
  saving: boolean;
  busy: boolean;
}>();
const emit = defineEmits<{ open: []; change: [status: ResourceActionStatus] }>();
const status = computed(() => props.row.actionStatus);
</script>

<style scoped>
.action-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 5px 6px 8px;
  border: 0;
  border-radius: 6px;
  font: inherit;
  font-size: 12px;
  font-weight: 650;
  white-space: nowrap;
  cursor: pointer;
}
.action-menu {
  min-width: 184px;
}
.action-menu .q-item {
  min-height: 40px;
}
.action-menu .action-status {
  align-self: flex-start;
  padding: 5px 8px;
}
button.action-status:disabled {
  cursor: default;
  opacity: 0.7;
}
button.action-status:hover:not(:disabled) {
  box-shadow: inset 0 0 0 1px currentColor;
}
.action-status:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: 2px;
}
.unregistered { color: #a23823; background: #fff0ed; }
.pending { color: #1d54af; background: #eaf2ff; }
.resolved { color: #14634c; background: #e8f7f1; }
:global(body.body--dark :is(.resource-results, .action-menu) .action-status.unregistered) { color: #ffc7c0; background: #4a292b; }
:global(body.body--dark :is(.resource-results, .action-menu) .action-status.pending) { color: #c2dcff; background: #203859; }
:global(body.body--dark :is(.resource-results, .action-menu) .action-status.resolved) { color: #bcebd2; background: #1e3d32; }
</style>
