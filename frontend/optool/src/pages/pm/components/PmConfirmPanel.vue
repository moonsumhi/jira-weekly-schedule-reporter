<template>
  <q-card class="confirm-panel" role="group" aria-labelledby="confirm-title" aria-describedby="confirm-message">
    <q-card-section>
      <h2 id="confirm-title" class="text-h6 q-ma-none">{{ title }}</h2>
      <p id="confirm-message">{{ message }}</p>
    </q-card-section>
    <q-card-actions align="right">
      <q-btn ref="cancelButton" flat label="취소" :disable="busy" @click="emit('cancel')" />
      <q-btn unelevated color="negative" :label="action" :loading="busy" @click="emit('confirm')" />
    </q-card-actions>
  </q-card>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import type { QBtn } from 'quasar'
defineProps<{ title: string; message: string; action: string; busy?: boolean }>()
const emit = defineEmits<{ confirm: []; cancel: [] }>()
const cancelButton = ref<QBtn>()
onMounted(() => cancelButton.value?.$el.focus())
</script>

<style scoped>
.confirm-panel { width: 440px; max-width: calc(100vw - 32px); color: var(--bo-text); }
.confirm-panel .q-card__section { padding: 20px 24px; }
.confirm-panel p { margin: 10px 0 0; color: var(--bo-secondary); word-break: keep-all; overflow-wrap: anywhere; }
.confirm-panel .q-card__actions { border-top: 1px solid var(--bo-border); }
</style>
