<template>
  <q-dialog v-model="open" no-backdrop-dismiss @show="focusInput" @hide="emit('close')">
    <q-card style="width: 420px; max-width: calc(100vw - 32px)">
      <q-card-section class="q-pb-sm">
        <div class="text-h6">{{ completing ? '처리 결과 입력' : '변경 사유 입력' }}</div>
        <div class="text-caption">
          {{ srNo || '선택한 SR' }}의 새 상태는 <strong>{{ SR_STATUS_LABEL[status] }}</strong
          >입니다.
        </div>
      </q-card-section>
      <q-card-section>
        <q-input
          ref="field"
          v-model="input"
          :label="completing ? '처리 결과 *' : '사유 *'"
          outlined
          autogrow
          :rows="3"
        />
      </q-card-section>
      <q-card-actions align="right">
        <q-btn flat label="취소" v-close-popup />
        <q-btn color="primary" label="변경" unelevated :disable="!input.trim()" @click="confirm" />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue';
import type { QInput } from 'quasar';
import { SR_STATUS_LABEL, type SRStatus, type SRStatusChange } from 'src/services/sr';

const props = defineProps<{ status: SRStatus; srNo?: string }>();
const emit = defineEmits<{ close: []; confirm: [change: SRStatusChange] }>();
const open = ref(true);
const field = ref<QInput>();
const input = ref('');
const completing = computed(() => props.status === 'COMPLETED');

function focusInput() {
  // 한글 조합이 끊기지 않도록 전환이 끝난 뒤 한 번만 포커스한다.
  void nextTick(() => field.value?.focus());
}
function confirm() {
  const text = input.value.trim();
  if (!open.value || !text) return;
  open.value = false;
  emit(
    'confirm',
    completing.value
      ? { status: props.status, process_result: text }
      : { status: props.status, reason: text },
  );
}
</script>
