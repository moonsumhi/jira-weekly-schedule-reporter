<template>
  <HealthResourceDetailDialog
    v-model="open"
    :record="detail?.record ?? null"
    :source-id="detail?.sourceId ?? ''"
    :report-date="detail?.reportDate ?? ''"
    action-loaded
    initial-tab="actions"
    @changed="emit('changed')"
  >
    <template #placeholder>
      <div v-if="error" role="alert" class="text-negative">
        {{ error }}
        <q-btn flat dense label="다시 불러오기" @click="load" />
      </div>
      <div v-else role="status" class="row items-center q-gutter-sm">
        <q-spinner color="primary" size="22px" />
        <span>조치 내역을 불러오는 중입니다.</span>
      </div>
      <div class="row justify-end q-mt-md">
        <q-btn flat color="primary" label="닫기" @click="open = false" />
      </div>
    </template>
  </HealthResourceDetailDialog>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import HealthResourceDetailDialog from 'src/pages/inspection/HealthResourceDetailDialog.vue'
import { useDialogHistory } from 'src/composables/useDialogHistory'
import { getAssetActionDetail, type AssetActionDetail } from 'src/services/assetWorkHistory'
import { getErrorMessage } from 'src/utils/http/error'

const props = defineProps<{ assetId: string; actionId: string }>()
const emit = defineEmits<{ close: []; changed: [] }>()
const open = ref(true)
const detail = ref<AssetActionDetail | null>(null)
const error = ref('')
useDialogHistory(open)
watch(open, value => { if (!value) emit('close') })

async function load() {
  error.value = ''
  try {
    detail.value = await getAssetActionDetail(props.assetId, props.actionId)
  } catch (e) {
    error.value = getErrorMessage(e, '조치 내역을 불러오지 못했습니다.')
  }
}
onMounted(load)
</script>
