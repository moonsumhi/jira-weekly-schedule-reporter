<template>
  <div class="inline-block relative-position">
    <q-chip
      :color="SR_STATUS_COLOR[status]"
      text-color="white"
      dense
      size="12px"
      class="sr-status-tone sr-status-chip-value"
      :class="'sr-status-tone--' + status.toLowerCase()"
      :clickable="!disabled"
      :disable="disabled"
      :aria-label="srNo + ' SR 상태 ' + SR_STATUS_LABEL[status]"
      :aria-haspopup="disabled ? undefined : 'true'"
    >
      <q-spinner v-if="saving" size="12px" class="q-mr-xs" />
      {{ SR_STATUS_LABEL[status] }}
      <q-popup-proxy v-if="!disabled" cover transition-show="scale" transition-hide="scale">
        <q-card flat>
          <q-list dense padding class="sr-status-menu" style="min-width: 160px">
            <q-item-label header class="text-caption q-pb-xs">상태 변경</q-item-label>
            <q-item
              v-for="option in options"
              :key="option.value"
              clickable
              v-close-popup
              :active="status === option.value"
              @click="select(option.value)"
            >
              <q-item-section>
                <q-badge
                  :color="SR_STATUS_COLOR[option.value]"
                  :label="option.label"
                  class="sr-status-tone"
                  :class="'sr-status-tone--' + option.value.toLowerCase()"
                  text-color="white"
                  style="font-size: 0.72rem"
                />
              </q-item-section>
            </q-item>
          </q-list>
        </q-card>
      </q-popup-proxy>
    </q-chip>
    <SrStatusInput
      v-if="pending"
      :status="pending"
      :sr-no="srNo"
      @close="pending = null"
      @confirm="save"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue';
import { useQuasar } from 'quasar';
import { useSrIssueCompletion } from 'src/composables/useSrIssueCompletion';
import {
  changeSRStatus,
  needsSrStatusInput,
  SR_STATUS_CHANGE_OPTIONS,
  SR_STATUS_COLOR,
  SR_STATUS_LABEL,
  type SRStatus,
  type SRStatusChange,
} from 'src/services/sr';
import SrStatusInput from './SrStatusInput.vue';

const props = defineProps<{
  srId: string;
  srNo: string;
  status: SRStatus;
  disable?: boolean;
  targets?: SRStatus[] | undefined;
}>();
const emit = defineEmits<{ changed: [status: SRStatus]; saving: [pending: boolean] }>();
const q = useQuasar();
const confirmIssueCompletion = useSrIssueCompletion();
const pending = ref<SRStatus | null>(null);
const saving = ref(false);
const options = computed(() =>
  SR_STATUS_CHANGE_OPTIONS.filter((opt) => !props.targets || props.targets.includes(opt.value)),
);
const disabled = computed(() => props.disable || saving.value || !options.value.length);
onBeforeUnmount(() => {
  if (saving.value) emit('saving', false);
});

function select(status: SRStatus) {
  if (disabled.value || props.status === status) return;
  if (needsSrStatusInput(status)) pending.value = status;
  else void save({ status });
}

async function save(change: SRStatusChange) {
  if (disabled.value || props.status === change.status) return;
  const id = props.srId;
  saving.value = true;
  emit('saving', true);
  try {
    const complete = await confirmIssueCompletion([id], change.status);
    const updated = await changeSRStatus(id, { ...change, complete_linked_issues: complete });
    if (id === props.srId) emit('changed', updated.status);
    q.notify({
      type: 'positive',
      message: `${props.srNo} 상태를 변경했습니다. (${SR_STATUS_LABEL[updated.status]})`,
    });
  } catch (e) {
    const detail = (e as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;
    q.notify({
      type: 'negative',
      message: typeof detail === 'string' ? detail : '상태 변경에 실패했습니다.',
    });
  } finally {
    saving.value = false;
    emit('saving', false);
  }
}
</script>

<style scoped>
.sr-status-chip-value {
  min-height: 24px;
  border-radius: 6px;
  padding-inline: 8px;
  font-weight: 550;
}
.sr-status-chip-value:is(
  .sr-status-tone--submitted,
  .sr-status-tone--assigned,
  .sr-status-tone--in_progress
) {
  background: var(--bo-accent-soft) !important;
  color: var(--bo-accent-ink) !important;
}
.sr-status-chip-value:is(.sr-status-tone--closed, .sr-status-tone--completed) {
  background: color-mix(in srgb, var(--bo-success) 10%, var(--bo-surface)) !important;
  color: var(--bo-success) !important;
}
:global(body.body--dark .sr-status-tone) {
  color: #edf3fb !important;
  border: 1px solid transparent;
}
:global(body.body--dark .sr-status-tone--draft),
:global(body.body--dark .sr-status-tone--cancelled) {
  background: #344155 !important;
  border-color: #7f91a9;
}
:global(body.body--dark .sr-status-tone--submitted),
:global(body.body--dark .sr-status-tone--assigned),
:global(body.body--dark .sr-status-tone--in_progress) {
  background: #234c75 !important;
  border-color: #6598c7;
}
:global(body.body--dark .sr-status-tone--reviewing),
:global(body.body--dark .sr-status-tone--pending_info) {
  background: #624720 !important;
  border-color: #c49a59;
}
:global(body.body--dark .sr-status-tone--rejected) {
  background: #632b35 !important;
  border-color: #bd6b7b;
}
:global(body.body--dark .sr-status-tone--approved) {
  background: #1c504c !important;
  border-color: #58a9a0;
}
:global(body.body--dark .sr-status-tone--completed),
:global(body.body--dark .sr-status-tone--closed) {
  background: #204c3a !important;
  border-color: #4b9b70;
}
:global(body.body--dark .sr-status-tone--confirming) {
  background: #4a3663 !important;
  border-color: #a282bf;
}
:global(body.body--dark .sr-status-tone--on_hold) {
  background: #4a3a31 !important;
  border-color: #a68b7b;
}
</style>
