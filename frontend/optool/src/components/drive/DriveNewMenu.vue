<template>
  <q-list style="min-width: 190px">
    <q-item clickable v-close-popup @click.stop="$emit('folder')">
      <q-item-section avatar><q-icon name="create_new_folder" /></q-item-section>
      <q-item-section>폴더 만들기</q-item-section>
    </q-item>
    <q-separator />
    <q-item v-for="kind in createKinds" :key="kind.value" clickable v-close-popup @click.stop="$emit('create', kind.value)">
      <q-item-section avatar><q-icon :name="kind.icon" /></q-item-section>
      <q-item-section>{{ kind.label }}</q-item-section>
    </q-item>
    <q-separator />
    <q-item clickable v-close-popup @click.stop="$emit('files')">
      <q-item-section avatar><q-icon name="upload_file" /></q-item-section>
      <q-item-section>파일 업로드</q-item-section>
    </q-item>
    <q-item clickable v-close-popup @click.stop="$emit('folders')">
      <q-item-section avatar><q-icon name="drive_folder_upload" /></q-item-section>
      <q-item-section>폴더 업로드</q-item-section>
    </q-item>
  </q-list>
</template>
<script setup lang="ts">
import type { DriveKind } from 'src/services/drive'
defineProps<{createKinds: {value: DriveKind; label: string; icon: string}[]}>()
defineEmits<{folder: []; create: [kind: DriveKind]; files: []; folders: []}>()
</script>
