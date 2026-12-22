<template>
  <q-list class="drive-document-actions" dense>
    <q-item clickable v-close-popup :disable="duplicating" @click.stop="emit('duplicate')">
      <q-item-section avatar><q-icon name="content_copy" /></q-item-section>
      <q-item-section>복제</q-item-section>
    </q-item>
    <q-item clickable v-close-popup @click.stop="emit('copyLink')">
      <q-item-section avatar><q-icon name="link" /></q-item-section>
      <q-item-section>링크 복사</q-item-section>
    </q-item>
    <q-item v-if="canMove" clickable v-close-popup @click.stop="emit('move')">
      <q-item-section avatar><q-icon name="drive_file_move" /></q-item-section>
      <q-item-section>폴더 이동</q-item-section>
    </q-item>
    <q-separator v-if="canRemove" />
    <q-item v-if="canRemove" clickable v-close-popup class="text-negative" @click.stop="emit('remove')">
      <q-item-section avatar><q-icon name="delete_outline" /></q-item-section>
      <q-item-section>파일 삭제</q-item-section>
    </q-item>
  </q-list>
</template>

<script setup lang="ts">
defineProps<{ canMove: boolean; canRemove: boolean; duplicating: boolean }>()
const emit = defineEmits<{
  duplicate: []
  copyLink: []
  move: []
  remove: []
}>()
</script>

<style scoped>
.drive-document-actions { min-width: 190px; padding: 6px; }
.drive-document-actions :deep(.q-item) { min-height: 38px; border-radius: 8px; }
</style>
