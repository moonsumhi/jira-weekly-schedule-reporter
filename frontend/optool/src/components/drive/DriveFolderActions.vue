<template>
  <q-list dense style="min-width: 180px">
    <q-item clickable v-close-popup @click="$emit('rename')">
      <q-item-section avatar><q-icon name="drive_file_rename_outline" /></q-item-section>
      <q-item-section>이름 변경</q-item-section>
    </q-item>
    <q-item clickable v-close-popup @click="$emit('move')">
      <q-item-section avatar><q-icon name="drive_file_move_outline" /></q-item-section>
      <q-item-section>폴더 이동</q-item-section>
    </q-item>
    <q-separator />
    <q-item clickable v-close-popup class="text-negative" @click="$emit('remove')">
      <q-item-section avatar><q-icon name="delete_outline" color="negative" /></q-item-section>
      <q-item-section>휴지통으로 이동</q-item-section>
    </q-item>
  </q-list>
</template>

<script setup lang="ts">
defineEmits<{
  rename: []
  move: []
  remove: []
}>()
</script>
