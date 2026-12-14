<template>
  <div v-if="expanded" class="sheet-backdrop" @click="expanded = false" />
  <q-card flat bordered tabindex="0" class="collaborative-sheet q-mt-md" :class="{ 'collaborative-sheet--expanded': expanded, 'collaborative-sheet--dark': $q.dark.isActive }" @keydown.esc.stop="expanded = false" @keydown.capture="editable && copySelectionOnShortcut($event)" @cut.capture="editable && cutSelectedRange($event)" @paste.capture="editable && pasteImageFromSelection($event)">
    <q-card-section class="row items-center q-gutter-sm">
      <div class="text-subtitle1 text-weight-medium">스프레드시트</div>
      <q-checkbox v-model="autoGrowCells" dense label="셀 높이 자동 늘리기" />
      <q-space />
      <q-btn flat dense :icon="expanded ? 'fullscreen_exit' : 'fullscreen'" :label="expanded ? '작게 보기' : '크게 보기'" @click="expanded = !expanded" />
      <span v-if="editable" class="text-caption text-grey-6">1초마다 다른 사용자의 수정 사항을 반영합니다</span>
      <q-btn flat dense icon="refresh" label="새로고침" @click="refresh()" />
      <q-btn flat dense icon="download" label="CSV 다운로드" @click="downloadCsv" />
      <q-btn flat dense icon="content_copy" label="선택 범위 복사" :disable="!selectedRange" @click="copySelectedRange" />
      <span class="text-caption text-grey-6">수식: =SUM(A1:A3), =VLOOKUP(A1,Sheet2!A1:C10,2,FALSE) · 다른 시트 참조: Sheet2!A1</span>
    </q-card-section>
    <q-separator />
    <q-card-section class="row items-center q-gutter-xs q-py-sm">
      <div v-for="tab in tabs" :key="tab.id" class="row items-center no-wrap">
        <q-btn dense no-caps :flat="activeTabId !== tab.id"
          :color="activeTabId === tab.id ? 'primary' : 'grey-7'" :label="tab.name" @click="switchTab(tab.id)" />
        <q-btn v-if="editable && tab.id !== 'main'" flat dense round icon="close" color="grey-7"
          :aria-label="`${tab.name} 삭제`" @click="deleteTab(tab)" />
      </div>
      <q-btn v-if="editable" flat dense icon="add" label="시트 추가" :disable="tabs.length >= 10" @click="addTab" />
    </q-card-section>
    <q-separator />
    <q-card-section v-if="loading" class="text-grey-6">표를 불러오는 중...</q-card-section>
    <q-card-section v-else class="sheet-scroll q-pa-none">
      <table class="sheet-grid" @pointermove="moveSelection" @pointerup="finishSelection" @lostpointercapture="stopSelection">
        <thead><tr><th class="sheet-corner"></th><th v-for="c in sheet.columns" :key="c">{{ columnName(c - 1) }}</th></tr></thead>
        <tbody>
          <tr v-for="r in sheet.rows" :key="r">
            <th>{{ r }}</th>
            <td v-for="c in sheet.columns" :key="c" :data-row="r - 1" :data-column="c - 1" :class="{ 'sheet-cell-busy': editorsFor(r - 1, c - 1).length, 'sheet-cell-selected': isSelected(r - 1, c - 1) }"
              @pointerdown="startSelection(r - 1, c - 1, $event)">
              <span v-if="editorsFor(r - 1, c - 1).length" class="sheet-editor-badge"
                :title="`${editorsFor(r - 1, c - 1).join(', ')} 수정 중`">
                {{ editorsFor(r - 1, c - 1)[0] }}{{ editorsFor(r - 1, c - 1).length > 1 ? ` 외 ${editorsFor(r - 1, c - 1).length - 1}명` : '' }} 수정 중
              </span>
              <div v-if="cellImage(r - 1, c - 1)" class="sheet-image-wrap">
                <img v-if="imageUrls[cellImage(r - 1, c - 1)!]" :src="imageUrls[cellImage(r - 1, c - 1)!]" :alt="`${columnName(c - 1)}${r} 이미지`" />
                <span v-else class="text-caption">이미지 불러오는 중…</span>
        <div class="sheet-image-actions" @pointerdown.stop>
                  <q-btn flat dense round size="sm" icon="content_copy" aria-label="이미지 복사" @click.stop="copyCellImage(r - 1, c - 1)" />
                  <q-btn v-if="editable" flat dense round size="sm" icon="delete_outline" aria-label="이미지 삭제" @click.stop="removeCellImage(r - 1, c - 1)" />
                </div>
              </div>
              <textarea
                v-auto-grow-sheet-cell="autoGrowCells"
                :class="{ 'auto-grow-cell': autoGrowCells }"
                :aria-label="`${columnName(c - 1)}${r}`"
                :data-cell="key(r - 1, c - 1)"
                :value="displayCellValue(r - 1, c - 1)"
                :title="cellTitle(r - 1, c - 1)"
                :readonly="!editable"
                maxlength="30000"
                rows="1"
                @focus="startEdit(r - 1, c - 1, $event)"
                @input="setDraft(r - 1, c - 1, $event)"
                @paste="pasteCell($event, r - 1, c - 1)"
                @blur="leaveCell(r - 1, c - 1)"
                @keydown.enter="moveToCell($event, r - 1, c - 1)"
                @keydown.tab="moveToNextColumn($event, r - 1, c - 1)"
              ></textarea>
            </td>
          </tr>
        </tbody>
      </table>
    </q-card-section>
    <q-separator v-if="editable" />
    <q-card-actions v-if="editable" align="left">
      <q-btn flat dense icon="add" label="행 추가" :disable="sheet.rows >= 200" @click="extend('rows')" />
      <q-btn flat dense icon="add" label="열 추가" :disable="sheet.columns >= 26" @click="extend('columns')" />
      <span class="text-caption text-grey-6 q-ml-auto">드래그: 범위 선택 · 선택 범위 복사 · Enter: 아래 셀 · Alt+Enter: 셀 안 줄바꿈 · 마지막 열에서 Tab: 열 추가 · 최대 200행 × 26열 · 셀당 30,000자</span>
    </q-card-actions>
  </q-card>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { api } from 'boot/axios'
import { resizeSheetCell, vAutoGrowSheetCell } from 'src/components/drive/autoGrowSheetCell'
import { createSheetFormulaEvaluator } from 'src/components/drive/sheetFormula'

interface Cell { value: string; image?: string; revision: number; editedBy?: string; editedAt?: string }
interface Sheet { rows: number; columns: number; version: number; cells: Record<string, Cell> }
interface EditorPresence { clientId: string; row: number; column: number; userName: string }
interface SheetTab { id: string; name: string }

const props = defineProps<{ documentId: string; editable?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const editable = computed(() => props.editable !== false)
const $q = useQuasar()
const expanded = ref(false)
const autoGrowCells = ref(localStorage.getItem('board-sheet-auto-grow') === 'true')
watch(autoGrowCells, enabled => localStorage.setItem('board-sheet-auto-grow', String(enabled)))
const sheet = ref<Sheet>({ rows: 20, columns: 8, version: 0, cells: {} })
const imageUrls = reactive<Record<string, string>>({})
const imageBlobs = new Map<string, Blob>()
const loadingImages = new Set<string>()
let imageGeneration = 0
const tabs = ref<SheetTab[]>([{ id: 'main', name: 'Sheet1' }])
const activeTabId = ref('main')
const sheetCache = ref<Record<string, Sheet>>({})
const drafts = reactive<Record<string, string>>({})
const baseRevisions = new Map<string, number>()
const baseValues = new Map<string, string>()
const pendingSaves = new Set<Promise<void>>()
type CellEdit = { row: number; column: number; before: string; after: string; revision: number }
type SheetEdit = { tab: string; changes: CellEdit[] }
const undoHistory: SheetEdit[] = []
let undoing = false
const loading = ref(true)
const presence = ref<EditorPresence[]>([])
const activeCell = ref<{ row: number; column: number } | null>(null)
type CellPosition = { row: number; column: number }
const selectionAnchor = ref<CellPosition | null>(null)
const selectionEnd = ref<CellPosition | null>(null)
const selecting = ref(false)
let formulaEdit: { input: HTMLTextAreaElement; start: number; end: number } | null = null
const selectedRange = computed(() => selectionAnchor.value && selectionEnd.value ? {
  startRow: Math.min(selectionAnchor.value.row, selectionEnd.value.row),
  endRow: Math.max(selectionAnchor.value.row, selectionEnd.value.row),
  startColumn: Math.min(selectionAnchor.value.column, selectionEnd.value.column),
  endColumn: Math.max(selectionAnchor.value.column, selectionEnd.value.column),
} : null)
function isSelected(row: number, column: number): boolean {
  const range = selectedRange.value
  return !!range && row >= range.startRow && row <= range.endRow && column >= range.startColumn && column <= range.endColumn
}
function startSelection(row: number, column: number, event: PointerEvent) {
  if (event.button !== 0) return
  const active = document.activeElement
  const table = (event.currentTarget as HTMLElement).closest('table')
  if (active instanceof HTMLTextAreaElement && active === event.target) return
  formulaEdit = editable.value && active instanceof HTMLTextAreaElement && table?.contains(active) && active.value.trimStart().startsWith('=')
    ? { input: active, start: active.selectionStart, end: active.selectionEnd } : null
  event.preventDefault()
  selectionAnchor.value = { row, column }
  selectionEnd.value = { row, column }
  selecting.value = true
  table?.setPointerCapture(event.pointerId)
}
function moveSelection(event: PointerEvent) {
  if (!selecting.value) return
  const table = event.currentTarget as HTMLTableElement
  const cell = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLTableCellElement>('td[data-row][data-column]')
  if (!cell || !table.contains(cell)) return
  selectionEnd.value = { row: Number(cell.dataset.row), column: Number(cell.dataset.column) }
}
function stopSelection() { selecting.value = false }
function finishSelection(event: PointerEvent) {
  if (!selecting.value) return
  moveSelection(event)
  const anchor = selectionAnchor.value
  const end = selectionEnd.value
  stopSelection()
  const table = event.currentTarget as HTMLTableElement
  if (table.hasPointerCapture(event.pointerId)) table.releasePointerCapture(event.pointerId)
  if (formulaEdit && anchor && end) {
    const firstRow = Math.min(anchor.row, end.row)
    const lastRow = Math.max(anchor.row, end.row)
    const firstColumn = Math.min(anchor.column, end.column)
    const lastColumn = Math.max(anchor.column, end.column)
    const first = `${columnName(firstColumn)}${firstRow + 1}`
    const last = `${columnName(lastColumn)}${lastRow + 1}`
    const reference = first === last ? first : `${first}:${last}`
    const { input, start, end: editEnd } = formulaEdit
    input.setRangeText(reference, start, editEnd, 'end')
    const id = input.dataset.cell
    if (id) drafts[id] = input.value
    formulaEdit = null
    return
  }
  formulaEdit = null
  if (anchor && end && anchor.row === end.row && anchor.column === end.column) {
    table.querySelector<HTMLTextAreaElement>(`textarea[data-cell="${key(anchor.row, anchor.column)}"]`)?.focus()
  } else if (anchor && end) {
    table.closest<HTMLElement>('.collaborative-sheet')?.focus()
  }
}
function copySelectionOnShortcut(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'z' && !event.shiftKey) {
    event.preventDefault()
    if (!event.isComposing) void undoLastEdit()
    return
  }
  const range = selectedRange.value
  if (range && range.startRow === range.endRow && range.startColumn === range.endColumn
    && cellImage(range.startRow, range.startColumn)
    && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'c') {
    event.preventDefault()
    void copyCellImage(range.startRow, range.startColumn)
    return
  }
  if (range && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'x') {
    const input = event.target as HTMLTextAreaElement
    if (!(input instanceof HTMLTextAreaElement && input.selectionStart !== input.selectionEnd
      && range.startRow === range.endRow && range.startColumn === range.endColumn
      && input.dataset.cell === key(range.startRow, range.startColumn))) {
      event.preventDefault()
      void cutSelectionByKeyboard()
    }
    return
  }
  if (!range || (range.startRow === range.endRow && range.startColumn === range.endColumn)) return
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'c') {
    event.preventDefault()
    void copySelectedRange()
  }
}
async function undoLastEdit() {
  if (undoing) return
  undoing = true
  try {
    await Promise.all([...pendingSaves])
    const active = activeCell.value
    if (active) {
      const id = key(active.row, active.column)
      const before = baseValues.get(id)
      if (before !== undefined && drafts[id] !== before) {
        drafts[id] = before
        const input = document.activeElement
        if (input instanceof HTMLTextAreaElement && input.dataset.cell === id) input.value = before
        return
      }
    }
    const edit = undoHistory.pop()
    if (!edit) return
    if (!tabs.value.some(tab => tab.id === edit.tab)) return
    const { data } = await api.get<Sheet>(url(), { params: tabParams(edit.tab) })
    if (edit.changes.some(change => {
      const current = data.cells[key(change.row, change.column)]
      return current?.revision !== change.revision || current.value !== change.after
    })) {
      $q.notify({ type: 'warning', message: '다른 사용자가 수정한 셀은 되돌릴 수 없습니다.' })
      return
    }
    await api.post(`${url()}/cells/batch`, { changes: edit.changes.map(change => ({
      row: change.row, column: change.column, value: change.before, expected_revision: change.revision,
    })) }, { params: tabParams(edit.tab) })
    emit('changed')
    const cells = { ...data.cells }
    edit.changes.forEach(change => {
      const id = key(change.row, change.column)
      cells[id] = { ...cells[id]!, value: change.before, revision: change.revision + 1 }
    })
    if (edit.tab === activeTabId.value) await refresh()
    else sheetCache.value = { ...sheetCache.value, [edit.tab]: { ...data, cells } }
  } catch { $q.notify({ type: 'negative', message: '수정을 되돌리지 못했습니다.' }) }
  finally { undoing = false }
}
async function copySelectedRange() {
  const range = selectedRange.value
  if (!range) return
  if (range.startRow === range.endRow && range.startColumn === range.endColumn
    && cellImage(range.startRow, range.startColumn)) {
    await copyCellImage(range.startRow, range.startColumn)
    return
  }
  const text = Array.from({ length: range.endRow - range.startRow + 1 }, (_, rowIndex) =>
    Array.from({ length: range.endColumn - range.startColumn + 1 }, (_, columnIndex) => {
      const row = range.startRow + rowIndex
      const column = range.startColumn + columnIndex
      return drafts[key(row, column)] ?? sheet.value.cells[key(row, column)]?.value ?? ''
    }).join('\t')).join('\n')
  try {
    await navigator.clipboard.writeText(text)
    $q.notify({ type: 'positive', message: '선택한 셀을 복사했습니다.' })
  } catch {
    $q.notify({ type: 'negative', message: '클립보드 접근이 차단되었습니다.' })
  }
}
function collectCutRange(): { text: string; changes: CellEdit[] } | null {
  const range = selectedRange.value
  if (!range) return null
  const changes: CellEdit[] = []
  const text = Array.from({ length: range.endRow - range.startRow + 1 }, (_, rowIndex) =>
    Array.from({ length: range.endColumn - range.startColumn + 1 }, (_, columnIndex) => {
      const row = range.startRow + rowIndex
      const column = range.startColumn + columnIndex
      const cell = sheet.value.cells[key(row, column)]
      const value = drafts[key(row, column)] ?? cell?.value ?? ''
      if (value) changes.push({ row, column, before: value, after: '', revision: cell?.revision ?? 0 })
      return value
    }).join('\t')).join('\n')
  return { text, changes }
}
function cutSelectedRange(event: ClipboardEvent) {
  const range = selectedRange.value
  if (!range) return
  const input = event.target as HTMLTextAreaElement
  if (input instanceof HTMLTextAreaElement && input.selectionStart !== input.selectionEnd
    && range.startRow === range.endRow && range.startColumn === range.endColumn
    && input.dataset.cell === key(range.startRow, range.startColumn)) return
  event.preventDefault()
  const cut = collectCutRange()
  if (!cut) return
  if (!event.clipboardData) {
    $q.notify({ type: 'negative', message: '클립보드에 접근할 수 없습니다.' })
    return
  }
  event.clipboardData.setData('text/plain', cut.text)
  if (cut.changes.length) void clearCutCells(cut.changes)
}

async function cutSelectionByKeyboard() {
  const cut = collectCutRange()
  if (!cut) return
  try {
    await navigator.clipboard.writeText(cut.text)
    if (cut.changes.length) await clearCutCells(cut.changes)
  } catch { $q.notify({ type: 'negative', message: '클립보드에 접근할 수 없습니다.' }) }
}

async function clearCutCells(changes: CellEdit[]) {
  const tab = activeTabId.value
  try {
    const input = document.activeElement
    if (input instanceof HTMLTextAreaElement && activeCell.value) input.blur()
    await Promise.all([...pendingSaves])
    const { data } = await api.get<Sheet>(url(), { params: tabParams(tab) })
    if (changes.some(change => {
      const current = data.cells[key(change.row, change.column)]
      return (current?.value ?? '') !== change.before
    })) throw new Error('changed')
    const updates = changes.map(change => ({ ...change,
      expected_revision: data.cells[key(change.row, change.column)]?.revision ?? 0,
    }))
    await api.post(`${url()}/cells/batch`, { changes: updates.map(change => ({
      row: change.row, column: change.column, value: '', expected_revision: change.expected_revision,
    })) }, { params: tabParams(tab) })
    emit('changed')
    undoHistory.push({ tab, changes: updates.map(change => ({ ...change, revision: change.expected_revision + 1 })) })
    if (undoHistory.length > 50) undoHistory.shift()
    if (activeTabId.value === tab) await refresh()
    else await loadTabs()
  } catch {
    $q.notify({ type: 'warning', message: '다른 사용자가 셀을 수정했거나 저장에 실패해 잘라내기를 취소했습니다.' })
    if (activeTabId.value === tab) await refresh()
  }
}
const formulaEvaluator = computed(() => {
  const cells = Object.fromEntries(Object.entries(sheet.value.cells).map(([id, cell]) => [id, cell.value]))
  const sheets = Object.fromEntries(tabs.value.map(tab => {
    const source = tab.id === activeTabId.value ? sheet.value : sheetCache.value[tab.id]
    return [tab.name, { rows: source?.rows ?? 20, columns: source?.columns ?? 8,
      cells: tab.id === activeTabId.value ? { ...cells, ...drafts }
        : Object.fromEntries(Object.entries(source?.cells ?? {}).map(([id, cell]) => [id, cell.value])) }]
  }))
  return createSheetFormulaEvaluator({ ...cells, ...drafts }, sheet.value.rows, sheet.value.columns,
    { sheetName: tabs.value.find(tab => tab.id === activeTabId.value)?.name ?? 'Sheet1', sheets })
})
function displayCellValue(row: number, column: number): string {
  const id = key(row, column)
  if (activeCell.value?.row === row && activeCell.value?.column === column) {
    return drafts[id] ?? sheet.value.cells[id]?.value ?? ''
  }
  return formulaEvaluator.value.evaluateCell(row, column)
}
function newClientId() {
  if (crypto.randomUUID) return crypto.randomUUID()
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}
const clientId = newClientId()
let timer: ReturnType<typeof setInterval> | undefined
let heartbeatTimer: ReturnType<typeof setInterval> | undefined
const url = () => `/drive/documents/${props.documentId}/sheet`
const tabParams = (tab = activeTabId.value) => ({ tab })
const key = (row: number, column: number) => `${row}:${column}`
const columnName = (column: number) => String.fromCharCode(65 + column)
const cellImage = (row: number, column: number) => sheet.value.cells[key(row, column)]?.image

function clearImageCache() {
  imageGeneration++
  for (const url of Object.values(imageUrls)) URL.revokeObjectURL(url)
  for (const id of Object.keys(imageUrls)) delete imageUrls[id]
  imageBlobs.clear()
  loadingImages.clear()
}

async function loadImage(imageId: string, tab: string) {
  if (imageUrls[imageId] || loadingImages.has(imageId)) return
  const generation = imageGeneration
  loadingImages.add(imageId)
  try {
    const { data } = await api.get<Blob>(`${url()}/images/${imageId}`, {
      params: tabParams(tab), responseType: 'blob',
    })
    if (generation === imageGeneration) {
      imageBlobs.set(imageId, data)
      imageUrls[imageId] = URL.createObjectURL(data)
    }
  } catch { /* The cell remains visible and can be retried on refresh. */ }
  finally { loadingImages.delete(imageId) }
}

function loadSheetImages(data: Sheet, tab: string) {
  for (const cell of Object.values(data.cells)) if (cell.image) void loadImage(cell.image, tab)
}

async function copyCellImage(row: number, column: number) {
  const imageId = cellImage(row, column)
  const blob = imageId ? imageBlobs.get(imageId) : undefined
  if (!blob) {
    $q.notify({ type: 'warning', message: '이미지를 불러온 뒤 다시 복사해 주세요.' })
    return
  }
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })])
    $q.notify({ type: 'positive', message: '이미지를 클립보드에 복사했습니다.' })
  } catch { $q.notify({ type: 'negative', message: '이미지 복사 권한을 확인해 주세요.' }) }
}

async function removeCellImage(row: number, column: number) {
  const cell = sheet.value.cells[key(row, column)]
  if (!cell?.image) return
  try {
    await api.delete(`${url()}/cells/${row}/${column}/image`, {
      params: { ...tabParams(), expected_revision: cell.revision },
    })
    await refresh()
  } catch {
    $q.notify({ type: 'negative', message: '이미지를 삭제하지 못했습니다. 셀을 새로고침한 뒤 다시 시도해 주세요.' })
    await refresh()
  }
}

async function pasteImage(file: File, row: number, column: number) {
  const tab = activeTabId.value
  const maxImageBytes = 16_000_000
  if (file.size > maxImageBytes) {
    $q.notify({ type: 'warning', message: '이미지가 16MB를 초과해 첨부할 수 없습니다.' })
    return
  }
  if (!['image/png', 'image/jpeg'].includes(file.type)) {
    $q.notify({ type: 'warning', message: 'PNG 또는 JPG 이미지만 붙여넣을 수 있습니다.' })
    return
  }
  try {
    const bitmap = await createImageBitmap(file)
    const scale = Math.min(1, 2400 / Math.max(bitmap.width, bitmap.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(bitmap.width * scale))
    canvas.height = Math.max(1, Math.round(bitmap.height * scale))
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    bitmap.close()
    const png = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/png'))
    if (!png || png.size > maxImageBytes) {
      $q.notify({ type: 'warning', message: '이미지가 16MB를 초과해 첨부할 수 없습니다.' })
      return
    }
    await Promise.all([...pendingSaves])
    const form = new FormData()
    form.append('file', png, 'cell-image.png')
    form.append('expected_revision', String(sheet.value.cells[key(row, column)]?.revision ?? 0))
    await api.post(`${url()}/cells/${row}/${column}/image`, form, { params: tabParams(tab) })
    emit('changed')
    delete drafts[key(row, column)]
    baseRevisions.delete(key(row, column))
    baseValues.delete(key(row, column))
    await refresh()
    $q.notify({ type: 'positive', message: '셀에 이미지를 붙여넣었습니다.' })
  } catch {
    $q.notify({ type: 'negative', message: '이미지를 붙여넣지 못했습니다. 셀을 새로고침한 뒤 다시 시도해 주세요.' })
    await refresh()
  }
}

async function refresh(silent = false) {
  const tab = activeTabId.value
  try {
    const { data } = await api.get<Sheet>(url(), { params: tabParams(tab) })
    sheetCache.value = { ...sheetCache.value, [tab]: data }
    if (activeTabId.value === tab) sheet.value = data
    loadSheetImages(data, tab)
  } catch {
    if (!silent) $q.notify({ type: 'negative', message: '스프레드시트를 불러오지 못했습니다.' })
  } finally {
    loading.value = false
  }
}

async function loadTabs() {
  try {
    const { data } = await api.get<SheetTab[]>(`${url()}/tabs`)
    tabs.value = data
    if (!data.some(tab => tab.id === activeTabId.value)) {
      await switchTab('main')
      return
    }
    await Promise.all(data.filter(tab => tab.id !== activeTabId.value).map(async tab => {
      const response = await api.get<Sheet>(url(), { params: tabParams(tab.id) })
      sheetCache.value = { ...sheetCache.value, [tab.id]: response.data }
    }))
  } catch { $q.notify({ type: 'warning', message: '시트 목록을 불러오지 못했습니다.' }) }
}

async function switchTab(tab: string) {
  if (tab === activeTabId.value) return
  await Promise.all([...pendingSaves])
  activeTabId.value = tab
  activeCell.value = null
  selectionAnchor.value = null
  selectionEnd.value = null
  for (const key of Object.keys(drafts)) delete drafts[key]
  baseRevisions.clear()
  baseValues.clear()
  presence.value = []
  sheet.value = sheetCache.value[tab] ?? { rows: 20, columns: 8, version: 0, cells: {} }
  await refresh()
  await loadPresence()
}

async function addTab() {
  try {
    const { data } = await api.post<SheetTab>(`${url()}/tabs`)
    tabs.value = [...tabs.value, data]
    await switchTab(data.id)
  } catch { $q.notify({ type: 'negative', message: '시트를 추가하지 못했습니다.' }) }
}

async function deleteTab(tab: SheetTab) {
  if (tab.id === 'main') return
  try {
    if (tab.id === activeTabId.value) await Promise.all([...pendingSaves])
    const { data } = await api.get<Sheet>(url(), { params: tabParams(tab.id) })
    if (Object.values(data.cells).some(cell => cell.value.length > 0)) {
      confirmDeleteTab(tab)
    } else await performDeleteTab(tab, false)
  } catch { $q.notify({ type: 'negative', message: '시트 정보를 확인하지 못했습니다.' }) }
}

function confirmDeleteTab(tab: SheetTab) {
  $q.dialog({ title: '시트 삭제', message: `${tab.name} 시트의 데이터가 모두 삭제됩니다. 계속할까요?`,
    cancel: true, persistent: true, ok: { label: '삭제', color: 'negative' } })
    .onOk(() => { void performDeleteTab(tab, true) })
}

async function performDeleteTab(tab: SheetTab, confirmData: boolean) {
  try {
    await api.delete(`${url()}/tabs/${tab.id}`, { params: { confirm_data: confirmData } })
    tabs.value = tabs.value.filter(item => item.id !== tab.id)
    const cache = { ...sheetCache.value }
    delete cache[tab.id]
    sheetCache.value = cache
    if (activeTabId.value === tab.id) await switchTab('main')
    $q.notify({ type: 'positive', message: `${tab.name} 시트를 삭제했습니다.` })
  } catch (error) {
    if (!confirmData && (error as { response?: { status?: number } }).response?.status === 409) {
      confirmDeleteTab(tab)
    } else $q.notify({ type: 'negative', message: '시트를 삭제하지 못했습니다.' })
  }
}

function startEdit(row: number, column: number, event: FocusEvent) {
  if (!editable.value) return
  const id = key(row, column)
  if (drafts[id] === undefined) drafts[id] = sheet.value.cells[id]?.value ?? ''
  if (!baseRevisions.has(id)) baseRevisions.set(id, sheet.value.cells[id]?.revision ?? 0)
  if (!baseValues.has(id)) baseValues.set(id, sheet.value.cells[id]?.value ?? '')
  activeCell.value = { row, column }
  const textarea = event.target as HTMLTextAreaElement
  textarea.value = drafts[id] ?? ''
  void sendPresence(row, column)
}

function editorsFor(row: number, column: number): string[] {
  return presence.value
    .filter((editor) => editor.row === row && editor.column === column && editor.clientId !== clientId)
    .map((editor) => editor.userName)
}

async function loadPresence() {
  const tab = activeTabId.value
  try {
    const { data } = await api.get<EditorPresence[]>(`${url()}/presence`, { params: tabParams(tab) })
    if (activeTabId.value === tab) presence.value = data
  } catch { /* The editing indicator is optional during a connection interruption. */ }
}

async function sendPresence(row: number, column: number) {
  if (!editable.value) return
  try {
    await api.put(`${url()}/presence/${clientId}`, { row, column }, { params: tabParams() })
  } catch { /* The cell can still be edited if presence is temporarily unavailable. */ }
}

function leaveCell(row: number, column: number) {
  if (!editable.value) return
  if (activeCell.value?.row === row && activeCell.value?.column === column) activeCell.value = null
  void api.delete(`${url()}/presence/${clientId}`, { params: { row, column, ...tabParams() } }).catch(() => undefined)
  const save = saveCell(row, column)
  pendingSaves.add(save)
  void save.finally(() => pendingSaves.delete(save))
}

function setDraft(row: number, column: number, event: Event) {
  if (!editable.value) return
  const textarea = event.target as HTMLTextAreaElement
  drafts[key(row, column)] = textarea.value
  resizeSheetCell(textarea, autoGrowCells.value)
}

async function moveToCell(event: KeyboardEvent, row: number, column: number) {
  if (event.isComposing) return
  event.preventDefault()
  if (event.altKey) {
    const textarea = event.target as HTMLTextAreaElement
    const start = textarea.selectionStart
    const end = textarea.selectionEnd
    if (textarea.value.length - (end - start) >= 30000) return
    drafts[key(row, column)] = textarea.value.slice(0, start) + '\n' + textarea.value.slice(end)
    await nextTick()
    textarea.setSelectionRange(start + 1, start + 1)
    return
  }
  const nextRow = row + (event.shiftKey ? -1 : 1)
  if (nextRow < 0 || nextRow >= 200) return
  const table = (event.target as HTMLTextAreaElement).closest('.collaborative-sheet')
  if (nextRow >= sheet.value.rows) await extend('rows')
  await nextTick()
  const nextInput = table?.querySelector<HTMLTextAreaElement>(`textarea[data-cell="${key(nextRow, column)}"]`)
  nextInput?.focus()
  nextInput?.select()
}

async function moveToNextColumn(event: KeyboardEvent, row: number, column: number) {
  if (event.isComposing || event.shiftKey || column !== sheet.value.columns - 1 || sheet.value.columns >= 26) return
  event.preventDefault()
  const table = (event.target as HTMLTextAreaElement).closest('.collaborative-sheet')
  await extend('columns')
  if (sheet.value.columns <= column + 1) return
  await nextTick()
  const nextInput = table?.querySelector<HTMLTextAreaElement>(`textarea[data-cell="${key(row, column + 1)}"]`)
  nextInput?.focus()
  nextInput?.select()
}

function pasteImageFromSelection(event: ClipboardEvent) {
  const imageItem = Array.from(event.clipboardData?.items ?? []).find(item =>
    item.type === 'image/png' || item.type === 'image/jpeg')
  const image = imageItem?.getAsFile()
  const cell = activeCell.value ?? (selectedRange.value ? {
    row: selectedRange.value.startRow, column: selectedRange.value.startColumn,
  } : null)
  if (!image || !cell) return
  event.preventDefault()
  void pasteImage(image, cell.row, cell.column)
}

function pasteCell(event: ClipboardEvent, row: number, column: number) {
  if (event.defaultPrevented) return
  const text = event.clipboardData?.getData('text/plain') ?? ''
  const input = event.target as HTMLTextAreaElement
  const start = input.selectionStart ?? input.value.length
  const end = input.selectionEnd ?? start
  const combined = input.value.slice(0, start) + text + input.value.slice(end)
  if (combined.length <= 30000) return
  event.preventDefault()
  drafts[key(row, column)] = combined.slice(0, 30000)
  $q.notify({ type: 'warning', message: '30,000자를 넘은 내용은 잘립니다.' })
}

async function saveCell(row: number, column: number) {
  if (!editable.value) return
  const tab = activeTabId.value
  const id = key(row, column)
  const value = drafts[id]
  if (value === undefined) return
  if (value === baseValues.get(id)) {
    delete drafts[id]
    baseRevisions.delete(id)
    baseValues.delete(id)
    return
  }
  try {
    const before = baseValues.get(id) ?? ''
    const { data } = await api.put<{ revision: number }>(`${url()}/cells/${row}/${column}`, {
      value,
      expected_revision: baseRevisions.get(id) ?? 0,
    }, { params: tabParams(tab) })
    emit('changed')
    undoHistory.push({ tab, changes: [{ row, column, before, after: value, revision: data.revision }] })
    if (undoHistory.length > 50) undoHistory.shift()
    delete drafts[id]
    baseRevisions.delete(id)
    baseValues.delete(id)
    await refresh()
  } catch (error: unknown) {
    const status = (error as { response?: { status?: number } })?.response?.status
    $q.notify({ type: 'negative', message: status === 409
      ? `${columnName(column)}${row + 1} 셀을 다른 사용자가 먼저 수정했습니다. 입력값을 복사한 뒤 새 값을 확인해 주세요.`
      : '셀을 저장하지 못했습니다. 입력값은 화면에 남아 있습니다.' })
    await refresh()
    if (status === 409) {
      baseRevisions.set(id, sheet.value.cells[id]?.revision ?? 0)
      baseValues.set(id, sheet.value.cells[id]?.value ?? '')
    }
  }
}

async function extend(dimension: 'rows' | 'columns') {
  if (!editable.value) return
  try {
    const { data } = await api.post<Sheet>(`${url()}/${dimension}`, { expected_version: sheet.value.version }, { params: tabParams() })
    sheet.value = data
  } catch {
    $q.notify({ type: 'warning', message: '표가 변경되었습니다. 새로고침 후 다시 시도해 주세요.' })
    await refresh()
  }
}

function cellTitle(row: number, column: number) {
  const cell = sheet.value.cells[key(row, column)]
  return cell?.editedAt ? `마지막 수정: ${new Date(cell.editedAt).toLocaleString()}` : ''
}

function downloadCsv() {
  const escape = (value: string) => {
    const safe = /^[-=+@]/.test(value) ? `'${value}` : value
    return `"${safe.replaceAll('"', '""')}"`
  }
  const lines = Array.from({ length: sheet.value.rows }, (_, row) =>
    Array.from({ length: sheet.value.columns }, (_, column) =>
      escape(formulaEvaluator.value.evaluateCell(row, column))).join(','))
  const blob = new Blob(['\uFEFF', lines.join('\r\n')], { type: 'text/csv;charset=utf-8' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = '게시판-공동편집표.csv'
  link.click()
  URL.revokeObjectURL(link.href)
}

watch(() => props.documentId, () => {
  clearImageCache()
  undoHistory.length = 0
  loading.value = true
  activeTabId.value = 'main'
  tabs.value = [{ id: 'main', name: 'Sheet1' }]
  sheetCache.value = {}
  activeCell.value = null
  presence.value = []
  void refresh()
  void loadTabs()
  void loadPresence()
})
onMounted(() => {
  window.addEventListener('pointerup', stopSelection)
  void refresh()
  void loadTabs()
  void loadPresence()
  let tick = 0
  timer = setInterval(() => { void refresh(true); void loadPresence(); if (++tick % 4 === 0) void loadTabs() }, 1000)
  heartbeatTimer = setInterval(() => {
    if (activeCell.value) void sendPresence(activeCell.value.row, activeCell.value.column)
  }, 2000)
})
onUnmounted(() => {
  clearImageCache()
  window.removeEventListener('pointerup', stopSelection)
  if (timer) clearInterval(timer)
  if (heartbeatTimer) clearInterval(heartbeatTimer)
  if (activeCell.value) {
    void api.delete(`${url()}/presence/${clientId}`, { params: { ...activeCell.value, ...tabParams() } }).catch(() => undefined)
  }
})
</script>

<style scoped>
.sheet-backdrop { position: fixed; inset: 0; z-index: 5999; background: rgba(0, 0, 0, .6); }
.collaborative-sheet--expanded { position: fixed; inset: 16px; z-index: 6000; display: flex; flex-direction: column; margin: 0 !important; background: #fff; box-shadow: 0 20px 60px rgba(0, 0, 0, .35); }
.collaborative-sheet--dark.collaborative-sheet--expanded,
.collaborative-sheet--dark.collaborative-sheet--expanded :deep(.q-card__section),
.collaborative-sheet--dark.collaborative-sheet--expanded :deep(.q-card__actions) { background: #1d293b !important; color: #e5edf8; }
.collaborative-sheet--dark.collaborative-sheet--expanded .sheet-grid td { background: #1d293b !important; color: #e5edf8; }
.sheet-scroll { overflow: auto; max-height: 65vh; }
.collaborative-sheet--expanded .sheet-scroll { flex: 1; max-height: none; min-height: 0; }
.sheet-grid { border-collapse: collapse; min-width: max-content; width: 100%; --sheet-grid-line: #b9c4d2; }
.collaborative-sheet--dark .sheet-grid { --sheet-grid-line: #58677c; }
.sheet-grid th, .sheet-grid td { border: 1px solid var(--sheet-grid-line); min-width: 120px; height: 34px; padding: 0; }
.sheet-grid th { min-width: 42px; padding: 0 8px; background: var(--q-secondary); color: white; position: sticky; top: 0; z-index: 1; }
.sheet-grid tbody th { left: 0; z-index: 1; }
.sheet-grid textarea { width: 100%; min-height: 33px; box-sizing: border-box; border: 0; padding: 4px 8px; outline: none; resize: vertical; background: transparent; color: inherit; font: inherit; }
.sheet-grid textarea.auto-grow-cell { max-height: 400px; resize: none; }
.sheet-grid textarea:focus { box-shadow: inset 0 0 0 2px var(--q-primary); }
.sheet-image-wrap { width: 160px; min-height: 92px; padding: 4px; display: flex; align-items: center; justify-content: center; position: relative; }
.sheet-image-wrap img { display: block; max-width: 100%; max-height: 120px; object-fit: contain; }
.sheet-image-actions { position: absolute; right: 2px; bottom: 2px; display: flex; gap: 2px; background: rgba(255, 255, 255, .9); border-radius: 4px; }
.collaborative-sheet--dark .sheet-image-actions { background: rgba(29, 41, 59, .94); }
.sheet-grid td { position: relative; }
.sheet-cell-busy { box-shadow: inset 0 0 0 2px var(--q-warning); }
.sheet-grid td.sheet-cell-selected { box-shadow: inset 0 0 0 2px var(--q-primary); background: rgba(55, 117, 220, .16) !important; }
.sheet-editor-badge { position: absolute; right: 2px; top: 1px; z-index: 1; max-width: 90%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 10px; line-height: 15px; padding: 0 4px; border-radius: 3px; background: var(--q-warning); color: #1c2430; pointer-events: none; }
.body--dark .sheet-grid td { background: #1d293b; }
.body--light .sheet-grid td { background: #fff; }
</style>
