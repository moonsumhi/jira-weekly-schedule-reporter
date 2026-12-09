<template>
  <q-page class="bo-page env-manage-page" padding :class="{ 'env-manage-page--dark': $q.dark.isActive }">
    <div class="row items-center q-mb-md bo-page-heading">
      <div role="heading" aria-level="1" class="text-h6 col bo-page-title">환경설정 관리</div>
    </div>

    <div class="row q-col-gutter-md">
      <!-- 좌측: 카테고리 목록 -->
      <div class="col-12 col-md-4">
        <q-card flat bordered class="env-panel">
          <q-card-section class="row items-center q-py-sm">
            <div class="text-subtitle2 col">카테고리</div>
            <q-btn flat dense round icon="add" size="sm" @click="openCreateCategory" />
          </q-card-section>
          <q-separator />
          <q-list separator>
            <q-item
              v-for="c in categories" :key="c.id"
              clickable
              :active="selected?.id === c.id"
              active-class="env-category--active"
              @click="selected = c"
            >
              <q-item-section>
                <q-item-label>{{ c.label }}</q-item-label>
                <q-item-label caption>{{ c.key }} · {{ c.items.length }}개</q-item-label>
              </q-item-section>
              <q-item-section v-if="c.isSystem" side>
                <q-icon name="lock" size="16px" color="grey-5">
                  <q-tooltip>시스템 기본 카테고리 (삭제 불가)</q-tooltip>
                </q-icon>
              </q-item-section>
            </q-item>
            <q-item v-if="!loading && categories.length === 0">
              <q-item-section class="env-empty">등록된 카테고리가 없습니다.</q-item-section>
            </q-item>
          </q-list>
        </q-card>
      </div>

      <!-- 우측: 선택된 카테고리의 항목 관리 -->
      <div class="col-12 col-md-8">
        <q-card v-if="selected" flat bordered class="env-panel">
          <q-card-section class="row items-center q-py-sm">
            <div class="text-subtitle2 col">{{ selected.label }} 항목</div>
            <q-btn
              v-if="!selected.isSystem"
              flat dense round icon="edit" size="sm" class="q-mr-xs"
              @click="openEditCategory(selected)"
            />
            <q-btn
              v-if="!selected.isSystem"
              flat dense round icon="delete" color="negative" size="sm" class="q-mr-sm"
              @click="confirmDeleteCategory(selected)"
            />
            <q-btn flat dense label="항목 추가" icon="add" color="primary" @click="openCreateItem" />
          </q-card-section>
          <q-separator />
          <q-list separator>
            <draggable
              v-model="selected.items"
              item-key="id"
              handle=".item-drag-handle"
              ghost-class="drag-ghost"
              @end="onItemDragEnd"
            >
              <template #item="{ element: item }">
                <q-item :key="item.id">
                  <q-item-section avatar style="min-width: 28px; padding-right: 2px">
                    <q-icon name="drag_indicator" class="item-drag-handle cursor-grab" color="grey-5" size="sm" />
                  </q-item-section>
                  <q-item-section>
                    <q-item-label :class="{ 'env-item-label--inactive': !item.isActive }">{{ item.label }}</q-item-label>
                    <q-item-label v-if="item.value && item.value !== item.label" caption>{{ item.value }}</q-item-label>
                  </q-item-section>
                  <q-item-section side>
                    <div class="row items-center q-gutter-xs">
                      <q-toggle :model-value="item.isActive" dense color="positive" @update:model-value="(v) => toggleItem(item, v)" />
                      <q-btn flat dense round icon="edit" size="sm" @click="openEditItem(item)" />
                      <q-btn flat dense round icon="delete" color="negative" size="sm" @click="confirmDeleteItem(item)" />
                    </div>
                  </q-item-section>
                </q-item>
              </template>
            </draggable>
            <q-item v-if="selected.items.length === 0">
              <q-item-section class="env-empty">등록된 항목이 없습니다.</q-item-section>
            </q-item>
          </q-list>
        </q-card>
        <q-card v-else flat bordered class="env-panel env-empty q-pa-xl text-center">
          왼쪽에서 카테고리를 선택하세요.
        </q-card>
      </div>
    </div>

    <!-- 카테고리 등록/수정 다이얼로그 -->
    <q-dialog v-model="categoryDialog" no-backdrop-dismiss no-route-dismiss>
      <q-card style="min-width: 420px; max-width: 90vw">
        <q-card-section class="text-h6">{{ categoryEditTarget ? '카테고리 수정' : '카테고리 등록' }}</q-card-section>
        <q-card-section class="q-gutter-md">
          <q-input
            v-if="!categoryEditTarget"
            v-model="categoryForm.key" label="키 (영문, 코드에서 참조) *" outlined dense autofocus
            hint="예: target_system"
          />
          <q-input v-model="categoryForm.label" label="표시 이름 *" outlined dense />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="primary" label="저장" :loading="categorySaving" @click="submitCategory" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- 항목 등록/수정 다이얼로그 -->
    <q-dialog v-model="itemDialog" no-backdrop-dismiss no-route-dismiss @show="onItemDialogShow">
      <q-card style="min-width: 420px; max-width: 90vw">
        <q-card-section class="text-h6">{{ itemEditTarget ? '항목 수정' : '항목 등록' }}</q-card-section>
        <q-card-section class="q-gutter-md">
          <template v-if="isDirectEmailCategory(selected?.key)">
            <q-input
              ref="itemLabelInputRef"
              v-model="itemForm.label"
              label="이름 *"
              hint="대상자를 식별할 수 있는 이름을 입력하세요"
              outlined dense
              autocomplete="off"
            />
            <q-input
              ref="incidentEmailInputRef"
              v-model="itemForm.value"
              type="email"
              label="이메일 *"
              hint="예: incident@example.com"
              outlined dense
              autocomplete="off"
              @keyup.enter="submitItem"
            />
          </template>
          <q-select
            v-else-if="isMemberPickerCategory(selected?.key)"
            ref="firewallPickRef"
            v-model="firewallPick"
            label="담당자 선택 *"
            outlined dense
            use-input fill-input hide-selected
            input-debounce="0"
            option-value="value" option-label="label"
            :options="userOptionsFiltered"
            @filter="filterUserOptions"
            @update:model-value="onPickFirewallUser"
          />
          <q-input v-else ref="itemLabelInputRef" v-model="itemForm.label" label="이름 *" outlined dense />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="primary" label="저장" :loading="itemSaving" :disable="itemSaving" @click="submitItem" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup lang="ts">
import { ref, onMounted, nextTick } from 'vue'
import { useQuasar } from 'quasar'
import type { QInput, QSelect } from 'quasar'
import draggable from 'vuedraggable'
import { api } from 'boot/axios'
import { envCategoryService, type EnvCategoryOut, type EnvItem } from 'src/services/envCategory'

const $q = useQuasar()

const categories = ref<EnvCategoryOut[]>([])
const selected = ref<EnvCategoryOut | null>(null)
const loading = ref(false)

// ── 회원 목록에서 선택하는 방식을 쓰는 카테고리 전용(방화벽 담당자 메일 등) ──
// label은 드롭다운에 보여줄 "이름 (이메일)" 표시 텍스트, name은 항목의 표시 이름으로
// 저장할 순수 이름, value는 실제 메일 발송에 쓰일 이메일.
const MEMBER_PICKER_CATEGORY_KEYS = ['firewall_notify_emails', 'vm_notify_emails']
const DIRECT_EMAIL_CATEGORY_KEYS = ['incident_notify_emails']
function isMemberPickerCategory(key: string | undefined): boolean {
  return !!key && MEMBER_PICKER_CATEGORY_KEYS.includes(key)
}
function isDirectEmailCategory(key: string | undefined): boolean {
  return !!key && DIRECT_EMAIL_CATEGORY_KEYS.includes(key)
}

interface UserOption { label: string; value: string; name: string }
const userOptionsAll = ref<UserOption[]>([])
const userOptionsFiltered = ref<UserOption[]>([])
const firewallPick = ref<UserOption | null>(null)
let userOptionsLoaded = false

function onPickFirewallUser(opt: UserOption | null) {
  if (!opt) return
  itemForm.value.label = opt.name
  itemForm.value.value = opt.value
}

async function loadUserOptions() {
  if (userOptionsLoaded) return
  try {
    // axios 인터셉터가 응답을 camelCase로 변환하므로 full_name이 아닌 fullName으로 온다.
    const res = await api.get<{ email: string; fullName?: string }[]>('/admin/users')
    userOptionsAll.value = res.data
      .filter((u) => u.email)
      .map((u) => ({ label: u.fullName ? `${u.fullName} (${u.email})` : u.email, value: u.email, name: u.fullName || u.email }))
    userOptionsLoaded = true
  } catch {
    $q.notify({ type: 'negative', message: '회원 목록을 불러오는데 실패했습니다' })
  }
}

function filterUserOptions(val: string, update: (cb: () => void) => void) {
  update(() => {
    const needle = val.toLowerCase()
    userOptionsFiltered.value = needle
      ? userOptionsAll.value.filter((o) => o.label.toLowerCase().includes(needle))
      : userOptionsAll.value
  })
}

async function load(keepSelection = true) {
  loading.value = true
  try {
    const loadedCategories = await envCategoryService.list()
    const vmCategoryIndex = loadedCategories.findIndex((category) => category.key === 'vm_notify_emails')
    const firewallCategoryIndex = loadedCategories.findIndex((category) => category.key === 'firewall_notify_emails')
    if (vmCategoryIndex >= 0 && firewallCategoryIndex >= 0) {
      const [vmCategory] = loadedCategories.splice(vmCategoryIndex, 1)
      const nextFirewallIndex = loadedCategories.findIndex((category) => category.key === 'firewall_notify_emails')
      loadedCategories.splice(nextFirewallIndex + 1, 0, vmCategory!)
    }
    categories.value = loadedCategories
    if (keepSelection && selected.value) {
      selected.value = categories.value.find((c) => c.id === selected.value?.id) ?? categories.value[0] ?? null
    } else {
      selected.value = categories.value[0] ?? null
    }
  } catch {
    $q.notify({ type: 'negative', message: '카테고리를 불러오는데 실패했습니다' })
  } finally {
    loading.value = false
  }
}

// ── 카테고리 CRUD ──
const categoryDialog = ref(false)
const categorySaving = ref(false)
const categoryEditTarget = ref<EnvCategoryOut | null>(null)
const categoryForm = ref({ key: '', label: '' })

function openCreateCategory() {
  categoryEditTarget.value = null
  categoryForm.value = { key: '', label: '' }
  categoryDialog.value = true
}

function openEditCategory(c: EnvCategoryOut) {
  categoryEditTarget.value = c
  categoryForm.value = { key: c.key, label: c.label }
  categoryDialog.value = true
}

async function submitCategory() {
  if (!categoryForm.value.label.trim() || (!categoryEditTarget.value && !categoryForm.value.key.trim())) {
    $q.notify({ type: 'warning', message: '필수 항목을 입력해주세요.', position: 'top' })
    return
  }
  categorySaving.value = true
  try {
    if (categoryEditTarget.value) {
      await envCategoryService.patchCategory(categoryEditTarget.value.id, { label: categoryForm.value.label.trim() })
    } else {
      await envCategoryService.createCategory({ key: categoryForm.value.key.trim(), label: categoryForm.value.label.trim() })
    }
    categoryDialog.value = false
    await load()
  } catch (e) {
    const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    $q.notify({ type: 'negative', message: msg || '저장에 실패했습니다' })
  } finally {
    categorySaving.value = false
  }
}

function confirmDeleteCategory(c: EnvCategoryOut) {
  $q.dialog({
    title: '카테고리 삭제',
    message: `'${c.label}' 카테고리를 삭제하시겠습니까? 하위 항목도 모두 삭제됩니다.`,
    cancel: true,
  }).onOk(() => {
    void (async () => {
      try {
        await envCategoryService.removeCategory(c.id)
        selected.value = null
        await load(false)
      } catch {
        $q.notify({ type: 'negative', message: '삭제에 실패했습니다' })
      }
    })()
  })
}

// ── 항목 CRUD ──
const itemDialog = ref(false)
const itemSaving = ref(false)
const itemEditTarget = ref<EnvItem | null>(null)
const itemForm = ref({ label: '', value: '' })
const firewallPickRef = ref<QSelect | null>(null)
const incidentEmailInputRef = ref<QInput | null>(null)
const itemLabelInputRef = ref<QInput | null>(null)

// autofocus 대신 다이얼로그 진입 트랜지션이 끝난 뒤 한 번만 포커스한다
// (동시에 걸리면 한글 IME 조합이 깨지는 문제 방지). 입력 필드는 서로 배타적으로
// 렌더링되므로 현재 렌더링된 쪽을 포커스한다.
function onItemDialogShow() {
  void nextTick(() => (itemLabelInputRef.value ?? incidentEmailInputRef.value ?? firewallPickRef.value)?.focus())
}

function openCreateItem() {
  itemEditTarget.value = null
  itemForm.value = { label: '', value: '' }
  firewallPick.value = null
  itemDialog.value = true
  if (isMemberPickerCategory(selected.value?.key)) void loadUserOptions()
}

function openEditItem(item: EnvItem) {
  itemEditTarget.value = item
  const legacyEmailOnlyItem = isDirectEmailCategory(selected.value?.key) && item.label === item.value
  itemForm.value = { label: legacyEmailOnlyItem ? '' : item.label, value: item.value ?? '' }
  firewallPick.value = null
  itemDialog.value = true
  if (isMemberPickerCategory(selected.value?.key)) void loadUserOptions()
}

async function submitItem() {
  if (!selected.value) return
  const isMemberPicker = isMemberPickerCategory(selected.value.key)
  const isDirectEmail = isDirectEmailCategory(selected.value.key)
  const email = itemForm.value.value.trim()

  if (!isDirectEmail && !itemForm.value.label.trim()) {
    $q.notify({ type: 'warning', message: '이름을 입력해주세요.', position: 'top' })
    return
  }
  if (isMemberPicker && !email) {
    $q.notify({ type: 'warning', message: '목록에서 담당자를 선택해주세요.', position: 'top' })
    return
  }
  if (isDirectEmail) {
    if (!itemForm.value.label.trim()) {
      $q.notify({ type: 'warning', message: '이름을 입력해주세요.', position: 'top' })
      return
    }
    if (!email) {
      $q.notify({ type: 'warning', message: '이메일을 입력해주세요.', position: 'top' })
      return
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      $q.notify({ type: 'warning', message: '올바른 이메일 형식으로 입력해주세요.', position: 'top' })
      return
    }
    const duplicated = selected.value.items.some((item) =>
      item.id !== itemEditTarget.value?.id && item.value?.trim().toLowerCase() === email.toLowerCase(),
    )
    if (duplicated) {
      $q.notify({ type: 'warning', message: '이미 등록된 이메일입니다.', position: 'top' })
      return
    }
  }
  itemSaving.value = true
  try {
    const payload = isDirectEmail
      ? { label: itemForm.value.label.trim(), value: email }
      : isMemberPicker
        ? { label: itemForm.value.label.trim(), value: email }
      : { label: itemForm.value.label.trim() }
    if (itemEditTarget.value) {
      await envCategoryService.patchItem(selected.value.id, itemEditTarget.value.id, payload)
    } else {
      await envCategoryService.addItem(selected.value.id, payload)
    }
    itemDialog.value = false
    await load()
  } catch (e) {
    const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    $q.notify({ type: 'negative', message: msg || '저장에 실패했습니다' })
  } finally {
    itemSaving.value = false
  }
}

async function toggleItem(item: EnvItem, active: boolean) {
  if (!selected.value) return
  try {
    await envCategoryService.patchItem(selected.value.id, item.id, { isActive: active })
    await load()
  } catch {
    $q.notify({ type: 'negative', message: '변경에 실패했습니다' })
  }
}

async function onItemDragEnd() {
  if (!selected.value) return
  const itemIds = selected.value.items.map((i) => i.id)
  try {
    await envCategoryService.reorderItems(selected.value.id, itemIds)
    await load()
  } catch {
    $q.notify({ type: 'negative', message: '순서 변경에 실패했습니다' })
    await load()
  }
}

function confirmDeleteItem(item: EnvItem) {
  if (!selected.value) return
  const categoryId = selected.value.id
  $q.dialog({
    title: '항목 삭제',
    message: `'${item.label}' 항목을 삭제하시겠습니까?`,
    cancel: true,
  }).onOk(() => {
    void (async () => {
      try {
        await envCategoryService.removeItem(categoryId, item.id)
        await load()
      } catch {
        $q.notify({ type: 'negative', message: '삭제에 실패했습니다' })
      }
    })()
  })
}

onMounted(() => { void load() })
</script>

<style scoped>
.env-category--active {
  background: #e3f2fd;
}
.env-empty {
  color: #9e9e9e;
}
.env-item-label--inactive {
  color: #bdbdbd;
}
.item-drag-handle {
  cursor: grab;
}
.drag-ghost {
  opacity: 0.4;
  background: #c8ebfb;
}
.env-manage-page--dark {
  color: #e2e8f0;
}
.env-manage-page--dark .env-panel {
  background: #182334;
  border-color: #334155;
  color: #e2e8f0;
}
.env-manage-page--dark :deep(.q-item) {
  color: #e2e8f0;
}
.env-manage-page--dark :deep(.q-item__label--caption),
.env-manage-page--dark .env-empty {
  color: #aebbd0;
}
.env-manage-page--dark :deep(.q-separator) {
  background: #334155;
}
.env-manage-page--dark :deep(.q-list--separator > .q-item-type + .q-item-type) {
  border-color: #334155;
}
.env-manage-page--dark .env-category--active {
  background: #1d3552;
  color: #bfdbfe;
}
.env-manage-page--dark .env-category--active :deep(.q-item__label--caption) {
  color: #bfdbfe;
}
.env-manage-page--dark .env-item-label--inactive {
  color: #94a3b8;
}
.env-manage-page--dark .drag-ghost {
  background: #1d3552;
  opacity: 0.6;
}
</style>
