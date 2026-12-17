<template>
  <section class="issue-links" aria-label="이슈 연결 설정">
    <div class="link-setting" role="group" aria-label="자산 연결">
      <q-toggle :model-value="assetsEnabled" label="자산 연결" left-label dense
        class="asset-toggle justify-between" :disable="disable" @update:model-value="setAssetsEnabled">
        <span v-if="workAssets.length" class="asset-count">{{ workAssets.length }}개</span>
        <q-tooltip anchor="top middle" self="bottom middle" :delay="500">
          연결한 자산의 운영 이력에 이슈가 표시됩니다.
        </q-tooltip>
      </q-toggle>
      <AssetLinks v-if="assetsEnabled" v-model="workAssets" editing expanded hide-category
        :disable="disable" :search-assets="searchAssets" hint="" />
      <slot name="asset-notice" />
    </div>
    <div v-if="canInspect" class="link-setting" role="group" aria-label="서버 점검">
      <q-toggle v-model="inspectionEnabled" :label="inspectionLabel" left-label dense
        class="inspection-toggle justify-between" :disable="disable" />
      <InspectionMonthPicker v-if="inspectionEnabled" v-model="inspectionMonth" :disable="disable" />
      <slot name="inspection-notice">
        <div v-if="inspectionEnabled" class="inspection-target" role="status">
          <span v-if="!workAssets.length" class="common-hint">연결된 자산이 없어 공통 작업으로 등록됩니다.</span>
          <span v-else>연결한 자산 {{ workAssets.length }}개가 점검 대상입니다.</span>
        </div>
      </slot>
    </div>
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import AssetLinks from 'src/components/AssetLinks.vue'
import InspectionMonthPicker from 'src/components/inspection/InspectionMonthPicker.vue'
import type { AssetLink } from 'src/services/assetLinks'
import { searchIssueAssets } from 'src/services/pm/issue'

const props = withDefaults(defineProps<{
  projectId: string
  canInspect: boolean
  disable: boolean
  inspectionLabel?: string
}>(), { inspectionLabel: '서버 점검에 추가' })

const workAssets = defineModel<AssetLink[]>({ required: true })
const inspectionEnabled = defineModel<boolean>('enabled', { required: true })
const inspectionMonth = defineModel<string>('month', { required: true })
const assetsEnabled = ref(workAssets.value.length > 0)
let previousAssets: AssetLink[] = []
const searchAssets = (search: string) => searchIssueAssets(props.projectId, search)

function setAssetsEnabled(value: boolean) {
  // 저장하기 전에 다시 켰을 때만 이번 편집에서 선택한 자산을 복원한다.
  if (!value) previousAssets = workAssets.value
  assetsEnabled.value = value
  workAssets.value = value ? previousAssets : []
}
</script>

<style scoped>
.issue-links {
  min-width: 0;
  color: var(--bo-text);
  font-size: 14px;
}
.link-setting { display: flex; flex-direction: column; gap: 8px; }
.link-setting + .link-setting {
  margin-top: 12px;
  padding-top: 8px;
  border-top: 1px solid var(--bo-border);
}
.link-setting > .q-toggle { min-height: 36px; padding-inline-end: 8px; font-weight: 600; }
.asset-count { margin-left: 8px; color: var(--bo-secondary); font-size: 13px; font-weight: 400; }
.inspection-target { font-size: 13px; color: var(--bo-secondary); word-break: keep-all; }
.issue-links .asset-links { margin: 0; max-width: none; }
.issue-links :deep(.asset-link-hint:not(.text-negative)) { display: none; }
.issue-links :deep(.asset-select-input .q-field--labeled .q-field__control-container) { padding-top: 22px; }
.issue-links :deep(.asset-select-input .q-field__append) { align-self: center; }
.issue-links :deep(.asset-select-input .q-field__native) { max-height: 124px; overflow-y: auto; }
.issue-links :deep(.asset-select-input .q-field__input) { font-size: 13px; }
.issue-links :deep(.q-chip ~ .q-field__input:placeholder-shown) { min-width: 20px !important; }
.issue-links :deep(.q-chip ~ .q-field__input::placeholder) { opacity: 0; }
.issue-links :deep(.q-chip) { max-width: calc(100% - 4px); min-height: 20px; height: auto; margin: 2px; font-size: 13px; }
.issue-links :deep(.q-chip__content) { white-space: normal; overflow-wrap: anywhere; min-width: 0; }

@media (max-width: 599px), (pointer: coarse) {
  .link-setting > .q-toggle { min-height: 44px; }
}
</style>
