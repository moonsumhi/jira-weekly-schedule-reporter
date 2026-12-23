<template>
  <q-menu context-menu><slot /></q-menu>
  <q-btn flat round dense icon="more_vert" :aria-label="label" @click.stop="$emit('select')" @dblclick.stop>
    <q-menu><slot /></q-menu>
  </q-btn>
</template>
<script setup lang="ts">
defineProps<{label:string}>()
defineEmits<{select: []}>()
</script>
