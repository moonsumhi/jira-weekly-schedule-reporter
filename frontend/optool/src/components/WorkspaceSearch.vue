<template>
  <button class="workspace-search" type="button" aria-label="메뉴 및 프로젝트 검색" aria-haspopup="dialog"
    aria-keyshortcuts="Control+k Meta+k" @click="show">
    <q-icon name="search" size="19px" />
    <span>{{ projects.length ? '메뉴 및 프로젝트 검색' : '메뉴 검색' }}</span>
    <kbd>{{ shortcut }}</kbd>
  </button>
  <q-dialog v-model="open" aria-label="빠른 이동" @hide="query = ''">
    <q-card class="quick-switch">
      <div class="switch-input">
        <q-icon name="search" size="22px" />
        <input v-model="query" autofocus type="text" autocomplete="off" role="combobox" aria-label="이동할 메뉴 또는 프로젝트"
          :placeholder="projects.length ? '메뉴명, 프로젝트명 또는 키 검색' : '메뉴명 검색'"
          aria-autocomplete="list" aria-expanded="true" aria-controls="workspace-results"
          :aria-activedescendant="results.length ? 'destination-' + cursor : undefined"
          @keydown="onInputKey" />
        <q-btn v-close-popup flat dense round icon="close" aria-label="검색 닫기" />
      </div>
      <div ref="list" class="switch-results" id="workspace-results" role="listbox" aria-label="검색 결과">
        <div v-for="(item, i) in results" :id="'destination-' + i" :key="item.link" role="option"
          :aria-selected="i === cursor" class="switch-row" @mousemove="cursor = i" @click="navigate(item)">
          <q-icon :name="resolveSidebarIcon(item.icon)" size="18px" />
          <div class="ellipsis">{{ item.title }}</div>
          <q-icon v-if="pinned.includes(item.link)" name="star" size="14px" />
          <span class="ellipsis">{{ item.group }}</span>
          <q-icon v-if="i === cursor" name="keyboard_return" size="16px" />
        </div>
        <p v-if="!results.length" class="switch-empty" role="status">일치하는 항목이 없습니다. 다른 검색어를 입력하세요.</p>
      </div>
      <div class="switch-hint">
        <kbd>↑</kbd><kbd>↓</kbd> 선택 <kbd>Enter</kbd> 이동 <kbd>Esc</kbd> 닫기
      </div>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { resolveSidebarIcon } from 'src/utils/sidebarIcons'
import type { Project } from 'src/services/pm/project'

export type Destination = { title: string; link: string; icon: string; group: string }
const props = defineProps<{ menus: Destination[]; pinned: string[]; projects: Project[] }>()
const router = useRouter()
const open = ref(false)
const list = ref<HTMLElement>()
const query = ref('')
const cursor = ref(0)
const shortcut = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘ K' : 'Ctrl K'
const results = computed(() => {
  const terms = query.value.trim().toLocaleLowerCase().split(/\s+/)
  const projects = props.projects.map(p => ({
    title: p.name, link: '/pm/projects/' + p.id, icon: 'fa-solid fa-folder-open', group: '프로젝트 · ' + p.key,
  }))
  return [...props.menus, ...projects]
    .filter(item => terms.every(term => (item.title + ' ' + item.group).toLocaleLowerCase().includes(term)))
    .sort((a, b) => Number(props.pinned.includes(b.link)) - Number(props.pinned.includes(a.link)))
})

watch(query, () => {
  cursor.value = 0
  if (list.value) list.value.scrollTop = 0
})
watch(results, items => { if (cursor.value >= items.length) cursor.value = 0 })
function show() {
  cursor.value = 0
  open.value = true
}
function navigate(item: Destination) {
  open.value = false
  void router.push(item.link)
}
function onInputKey(e: KeyboardEvent) {
  if (e.isComposing || !results.value.length) return
  if (e.key === 'Enter') {
    e.preventDefault()
    const item = results.value[cursor.value]
    if (item) navigate(item)
  } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    const n = results.value.length
    cursor.value = (cursor.value + n + (e.key === 'ArrowDown' ? 1 : -1)) % n
    void nextTick(() => list.value?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }))
  }
}
function handleShortcut(e: KeyboardEvent) {
  if (e.defaultPrevented || e.isComposing || e.repeat || e.altKey || e.shiftKey || !(e.metaKey || e.ctrlKey) || e.code !== 'KeyK') return
  if (!open.value && (document.querySelector('.q-dialog') ||
      (e.target instanceof HTMLElement && (e.target.isContentEditable || e.target.closest('input,textarea,select'))))) return
  e.preventDefault()
  if (open.value) open.value = false
  else show()
}
onMounted(() => window.addEventListener('keydown', handleShortcut))
onUnmounted(() => window.removeEventListener('keydown', handleShortcut))
</script>

<style scoped>
.workspace-search, .switch-input, .switch-row, .switch-hint { display: flex; align-items: center; }
.workspace-search {
  gap: 8px;
  width: clamp(226px, 22vw, 340px);
  padding: 0 9px 0 12px;
  height: 36px;
  border-radius: var(--bo-control-radius);
  background: var(--bo-surface-subtle);
  border: 1px solid var(--bo-border);
  color: var(--bo-muted);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
  transition: border-color 140ms ease-out;
}
.workspace-search:hover { border-color: var(--bo-border-strong); color: var(--bo-text); }
kbd {
  font: inherit;
  font-size: 11px;
  padding: 1px 5px;
  border: 1px solid var(--bo-border);
  border-radius: 4px;
  color: var(--bo-secondary);
  background: var(--bo-surface);
}
.workspace-search kbd { margin-left: auto; }
.quick-switch { width: 560px; display: flex; flex-direction: column; color: var(--bo-text); }
.switch-input { padding: 12px 16px; gap: 12px; border-bottom: 1px solid var(--bo-border); }
.switch-input input { flex: 1; min-width: 0; font: inherit; font-size: 16px; background: transparent; color: inherit; border: 0; outline: none; }
.switch-input:focus-within { border-color: var(--q-primary); }
.switch-input input::placeholder, .switch-input .q-icon { color: var(--bo-muted); }
.switch-results { padding: 8px; height: min(46vh, 396px); overflow-y: auto; }
.switch-row { cursor: pointer; gap: 10px; padding: 10px 12px; border-radius: 7px; font-weight: 550; }
.switch-row .q-icon { flex: none; color: var(--bo-secondary); }
.switch-row span { margin-left: auto; font-size: 12px; font-weight: 400; color: var(--bo-muted); max-width: 40%; flex-shrink: 0; }
.switch-row[aria-selected="true"] { background: var(--bo-accent-soft); color: var(--bo-accent-ink); }
.switch-empty { padding: 32px 12px; color: var(--bo-muted); text-align: center; }
.switch-hint { gap: 4px; padding: 12px 20px; font-size: 12px; color: var(--bo-muted); border-top: 1px solid var(--bo-border); }
.switch-hint kbd:nth-child(n+3) { margin-left: 10px; }
@media (max-width: 760px) {
  .workspace-search { width: 36px; justify-content: center; border: 0; background: none; padding: 0; color: inherit; }
  .workspace-search span, .workspace-search kbd, .switch-hint { display: none; }
}
</style>
