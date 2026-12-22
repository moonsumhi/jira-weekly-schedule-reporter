<template>
  <section ref="panel" class="issue-asset-links" :aria-label="canInspect ? '자산 연결 및 서버 점검' : '자산 연결'">
    <IssueLinkFields :key="formVersion" v-model="selected" v-model:enabled="enabled"
      v-model:month="month" :project-id="issue.projectId" :can-inspect="canInspect" :disable="saving"
      :inspection-label="hasActive ? '서버 점검에 반영' : '서버 점검에 추가'">
      <template #asset-notice>
        <div v-if="assetsChanged && !selected.length" class="link-message" role="status">
          저장하면 이슈의 자산 연결이 모두 해제됩니다.
        </div>
        <AssetLinks v-if="linked.length && !showActions" class="link-details"
          :model-value="linked" :search-assets="searchAssets" hint="" :before-navigate="beforeNavigate">
          <template #trigger-label>자산 상세</template>
        </AssetLinks>
      </template>
      <template #inspection-notice>
        <div v-if="includeInspection && inspections?.error" class="link-message" role="alert">
          점검 이력을 확인하지 못했습니다.
          <q-btn flat dense color="primary" label="다시 불러오기" @click="inspections.load()" />
        </div>
        <div v-else-if="notice" class="link-message" role="status">{{ notice }}</div>
      </template>
    </IssueLinkFields>
    <div v-if="error" class="text-negative text-caption q-mt-sm" role="alert">{{ error }}</div>
    <div v-if="showActions" class="link-actions">
      <q-btn flat dense label="취소" :disable="saving" @click="reset" />
      <q-btn unelevated color="primary" :label="saveLabel" :loading="saving"
        :disable="!canSave" @click="save" />
    </div>
    <InspectionLinks v-if="canInspect" v-show="showHistory"
      ref="inspections" class="link-details q-mt-sm" :issue-id="issue.id" :allow-add="false"
      :before-navigate="beforeNavigate" />
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Notify, Screen } from 'quasar'
import AssetLinks from 'src/components/AssetLinks.vue'
import InspectionLinks from 'src/components/inspection/InspectionLinks.vue'
import IssueLinkFields from './IssueLinkFields.vue'
import { searchIssueAssets, updateIssue, type Issue } from 'src/services/pm/issue'
import { inspectionTargets, sameAssetIds, saveIssueInspection } from 'src/services/pm/issueInspection'
import { thisMonth } from 'src/services/inspection'
import type { AssetLink } from 'src/services/assetLinks'
import { useAuthStore } from 'src/stores/auth'
import { getErrorMessage } from 'src/utils/http/error'

const props = defineProps<{ issue: Issue; beforeNavigate: () => Promise<void> }>()
const emit = defineEmits<{ saved: [issue: Issue] }>()
const auth = useAuthStore()
const panel = ref<HTMLElement>()
const canInspect = computed(() => !!(auth.me?.isAdmin || auth.me?.permissions?.includes('server_check')))
const inspections = ref<InstanceType<typeof InspectionLinks>>()
const linked = computed(() => props.issue.linkedAssets ?? [])
const searchAssets = (search: string) => searchIssueAssets(props.issue.projectId, search)
const draft = ref<AssetLink[] | null>(null)
const selected = computed({
  get: () => draft.value ?? linked.value,
  set: (assets: AssetLink[]) => { draft.value = assets },
})
const formVersion = ref(0)
const saving = ref(false)
defineExpose({ saving })
const error = ref('')
const enabled = ref(false)
const month = ref(thisMonth())
const includeInspection = computed(() => canInspect.value && enabled.value)
const assetsChanged = computed(() => !sameAssetIds(selected.value, linked.value))
const showActions = computed(() => assetsChanged.value || includeInspection.value || saving.value)
const tasks = computed(() => inspections.value?.tasks ?? [])
// 재조회 중에도 열린 메뉴가 기준으로 삼는 버튼을 유지한다.
const showHistory = computed(() => !showActions.value &&
  (tasks.value.length > 0 || inspections.value?.error || inspections.value?.expanded))
const hasActive = computed(() => tasks.value.some(t => t.state === 'ACTIVE'))
const occurrence = computed(() => tasks.value.find(t => t.month === month.value))
const active = computed(() => occurrence.value?.state === 'ACTIVE' ? occurrence.value : undefined)
const locked = computed(() => occurrence.value?.state === 'ROLLED'
  || (month.value < thisMonth() && active.value?.issue.status === 'DONE'))
const targetsChanged = computed(() => !active.value
  || active.value.common !== (selected.value.length === 0)
  || !sameAssetIds(active.value.assets, selected.value))
const canSave = computed(() => {
  if (!includeInspection.value) return assetsChanged.value
  if (!inspections.value || inspections.value.loading || inspections.value.error || locked.value) return false
  return assetsChanged.value || targetsChanged.value
})
const saveLabel = computed(() => {
  if (!includeInspection.value) return '자산 저장'
  if (!targetsChanged.value) return assetsChanged.value ? '자산 저장' : '점검 대상 변경'
  if (assetsChanged.value) return '자산 및 점검 저장'
  if (occurrence.value?.state === 'EXCLUDED') return '점검 다시 연결'
  return active.value ? '점검 대상 변경' : '점검에 추가'
})
const notice = computed(() => {
  if (!includeInspection.value) return hasActive.value && assetsChanged.value ? '자산만 저장하면 기존 점검 대상은 그대로 유지됩니다.' : ''
  if (inspections.value?.loading) return '연결된 점검을 확인하고 있습니다.'
  if (occurrence.value?.state === 'ROLLED') return '이미 이월된 작업입니다. 다른 점검 월을 선택해 주세요.'
  if (locked.value) return '지난달까지 완료된 점검의 대상은 변경할 수 없습니다.'
  const nextTarget = selected.value.length ? `연결한 자산 ${selected.value.length}개로` : '공통 작업으로'
  if (occurrence.value?.state === 'EXCLUDED') return `제외했던 점검 작업을 ${nextTarget} 다시 연결합니다.`
  if (active.value) {
    if (!targetsChanged.value) return active.value.common
      ? '선택한 월에 이미 공통 작업으로 등록되어 있습니다.'
      : '선택한 월에 같은 대상으로 등록된 점검이 있습니다.'
    const assets = active.value.assets
    const first = assets[0]?.current?.name || assets[0]?.name
    const target = active.value.common ? '공통 작업' : (first || '없음') + (assets.length > 1 ? ` 외 ${assets.length - 1}개` : '')
    return `점검 대상을 ${target}에서 ${nextTarget} 변경합니다.`
  }
  return ''
})

function reset() {
  const focusTarget = includeInspection.value ? '.inspection-toggle' : '.asset-toggle'
  const restoreFocus = panel.value?.contains(document.activeElement)
  draft.value = null
  month.value = thisMonth()
  enabled.value = false
  error.value = ''
  // 저장 전 스위치를 끌 때만 보관하는 자산 목록도 초기화한다.
  formVersion.value++
  if (restoreFocus) void nextTick(() => panel.value?.querySelector<HTMLElement>(focusTarget)?.focus())
}
watch([selected, month, enabled], () => { error.value = '' })
watch(includeInspection, on => { if (on) void inspections.value?.load() })
watch(() => props.issue.status, () => {
  if (tasks.value.length || inspections.value?.loading) void inspections.value?.load(true)
})

let disposed = false
onBeforeUnmount(() => { disposed = true })
async function save() {
  if (saving.value || !canSave.value) return
  const { id, projectId } = props.issue
  const assetIds = selected.value.map(a => a.id)
  const updateAssets = assetsChanged.value
  const updateInspection = includeInspection.value && targetsChanged.value
  const existing = active.value
  saving.value = true
  error.value = ''
  let assetsSaved = false
  try {
    const targets = updateInspection ? await inspectionTargets(assetIds) : null
    if (updateAssets) {
      const updated = await updateIssue(projectId, id, { asset_ids: assetIds })
      assetsSaved = true
      if (!disposed) emit('saved', updated)
    }
    if (targets) {
      await saveIssueInspection({ issue_id: id, month: month.value, ...targets }, existing)
      void inspections.value?.load(true)
    }
    reset()
    Notify.create({
      type: 'positive',
      message: targets ? '서버 점검에 반영했습니다.' : '연결 자산을 저장했습니다.',
      position: Screen.lt.sm ? 'top' : 'bottom',
    })
  } catch (e) {
    const message = getErrorMessage(e, '저장하지 못했습니다. 다시 시도해 주세요.')
    error.value = assetsSaved ? `자산은 저장되었습니다. ${message}` : message
    if (disposed) Notify.create({ type: 'negative', message: error.value })
    if (updateInspection) void inspections.value?.load(true)
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.link-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 8px; margin-top: 12px; }
.link-details { width: 100%; min-width: 0; }
.link-details.asset-links { margin: 0; max-width: none; }
.link-details :deep(.q-btn) {
  width: 100%;
  min-height: 36px;
  padding: 6px 10px;
  border: 1px solid var(--bo-border);
  border-radius: var(--bo-control-radius);
  background: var(--bo-surface);
  color: var(--bo-secondary);
  font-size: 13px;
  font-weight: 500;
}
.link-details :deep(.q-btn__content) { gap: 8px; justify-content: flex-start; }
.link-details :deep(.q-icon) { color: var(--bo-muted); }
.link-details :deep(.linked-assets-trigger .q-icon) { font-size: 18px; }
.link-details :deep(.linked-assets-trigger .ellipsis) { margin-right: auto; }
.link-details :deep(.q-btn:hover),
.link-details :deep(.q-btn:focus-visible) { border-color: var(--bo-border-strong); }
@media (max-width: 599px), (pointer: coarse) {
  .link-details :deep(.q-btn) { min-height: 44px; }
}
.link-message { font-size: 13px; color: var(--bo-secondary); word-break: keep-all; overflow-wrap: anywhere; }
</style>
