<template>
  <q-dialog v-if="!embedded" v-bind="$attrs" :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)" @show="emit('show')" @hide="emit('hide')">
    <slot />
  </q-dialog>
  <slot v-else-if="modelValue" />
</template>

<script setup lang="ts">
import { watch } from 'vue'

defineOptions({ inheritAttrs: false })
const props = defineProps<{ modelValue: boolean; embedded?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [boolean]; show: []; hide: [] }>()

// 연간 업무 창 안에서는 새 포털을 만들지 않고, 화면 교체 후에 기존 폼의 준비 작업을 실행한다.
watch(() => props.modelValue, open => {
  if (!props.embedded) return
  if (open) emit('show')
  else emit('hide')
}, { flush: 'post' })
</script>
