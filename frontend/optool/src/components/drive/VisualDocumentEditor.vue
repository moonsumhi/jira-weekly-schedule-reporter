<template>
  <div class="visual-editor" :class="[{ 'visual-editor--dark': $q.dark.isActive }, `visual-editor--${document.kind}`]">
    <div v-if="!readonly" class="visual-editor__toolbar row items-center q-gutter-sm q-pa-sm">
      <template v-if="document.kind === 'mindmap'">
        <q-btn outline dense icon="account_tree" label="하위 가지" :disable="document.nodes.length >= 100" @click="addMindmapNode(false)" />
        <q-btn outline dense icon="playlist_add" label="같은 단계 가지" :disable="!selectedId || selectedId === document.nodes[0]?.id || document.nodes.length >= 100" @click="addMindmapNode(true)" />
        <span class="text-caption">중심 주제를 선택하고 가지를 추가하세요. 구조는 자동으로 정렬됩니다.</span>
      </template>
      <template v-else>
        <q-btn-dropdown outline dense icon="category" label="도형 추가" :disable="document.nodes.length >= 100">
          <q-list dense>
            <q-item v-for="shape in shapes" :key="shape.value" v-close-popup clickable @click="addDiagramNode(shape.value, shape.label)">
              <q-item-section avatar><q-icon :name="shape.icon" /></q-item-section>
              <q-item-section>{{ shape.label }}</q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
        <q-btn outline dense icon="device_hub" label="화살표 연결" :color="connecting ? 'primary' : undefined" :disable="!selectedId" @click="connecting = !connecting" />
        <span class="text-caption">도형을 자유롭게 옮기고 연결할 수 있습니다.</span>
      </template>
      <q-btn v-if="selectedId" flat dense icon="delete_outline" label="선택 삭제" color="negative" :disable="document.kind === 'mindmap' && selectedId === document.nodes[0]?.id" @click="removeSelected" />
      <span v-if="connecting" class="text-primary text-caption">연결할 도형을 선택하세요.</span>
    </div>
    <div class="visual-editor__scroll">
      <div class="visual-editor__canvas" :style="{ width: `${canvasWidth}px`, height: `${canvasHeight}px` }" @click.self="selectedId = null">
        <svg class="visual-editor__edges" :viewBox="`0 0 ${canvasWidth} ${canvasHeight}`" aria-hidden="true">
          <defs><marker id="visual-arrow" markerWidth="9" markerHeight="9" refX="7" refY="4.5" orient="auto"><path d="M0 0 L9 4.5 L0 9" fill="none" stroke="currentColor" stroke-width="1.5" /></marker></defs>
          <template v-for="(edge, index) in document.edges" :key="`${edge.from}-${edge.to}-${index}`">
            <path v-if="document.kind === 'mindmap'" :d="mindmapPath(edge)" fill="none" :stroke="branchColor(edge.to)" stroke-width="3" />
            <line v-else :x1="position(edge.from).x + 160" :y1="position(edge.from).y + 34" :x2="position(edge.to).x" :y2="position(edge.to).y + 34" stroke="currentColor" stroke-width="2" marker-end="url(#visual-arrow)" />
          </template>
        </svg>
        <button v-for="node in document.nodes" :key="node.id" type="button" class="visual-editor__node"
          :class="[`visual-editor__node--${document.kind === 'mindmap' ? 'branch' : node.shape ?? 'rectangle'}`, { 'visual-editor__node--root': document.kind === 'mindmap' && node.id === document.nodes[0]?.id, 'visual-editor__node--selected': selectedId === node.id }]"
          :style="{ left: `${position(node.id).x}px`, top: `${position(node.id).y}px`, '--branch-color': branchColor(node.id) }"
          @click.stop="selectNode(node.id)" @pointerdown="startDrag($event, node.id)" @pointermove="moveDrag($event)" @pointerup="endDrag($event)" @pointercancel="endDrag($event)">
          <template v-if="document.kind === 'diagram' && node.shape === 'entity'">
            <span class="visual-editor__entity-title">{{ node.text.split('\n')[0] || '엔티티' }}</span>
            <span class="visual-editor__entity-fields">{{ node.text.split('\n').slice(1).join('\n') || '속성을 입력하세요' }}</span>
          </template>
          <span v-else class="visual-editor__node-label">{{ node.text || '내용 없음' }}</span>
        </button>
      </div>
    </div>
    <div v-if="!readonly && selectedNode" class="q-pa-sm visual-editor__properties">
      <q-input :model-value="selectedNode.text" dense outlined :type="selectedNode.shape === 'entity' ? 'textarea' : 'text'" :label="selectedNode.shape === 'entity' ? '첫 줄: 엔티티명 / 다음 줄부터: 속성' : document.kind === 'mindmap' ? '가지 내용' : '도형 내용'" maxlength="200" @update:model-value="updateText(String($event))" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { createVisualDocument, parseVisualDocument, serializeVisualDocument, type VisualDocument, type VisualEdge, type VisualKind, type VisualShape } from './visualDocument'

const props = defineProps<{ modelValue: string; kind: VisualKind; readonly?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const document = ref<VisualDocument>(parseVisualDocument(props.modelValue) ?? createVisualDocument(props.kind))
const selectedId = ref<string | null>(null)
const connecting = ref(false)
const selectedNode = computed(() => document.value.nodes.find(node => node.id === selectedId.value))
const shapes: { value: VisualShape; label: string; icon: string }[] = [
  { value: 'rectangle', label: '처리 단계', icon: 'crop_square' },
  { value: 'ellipse', label: '시작·종료', icon: 'radio_button_unchecked' },
  { value: 'diamond', label: '판단', icon: 'change_history' },
  { value: 'parallelogram', label: '입력·출력', icon: 'input' },
  { value: 'document', label: '문서', icon: 'description' },
  { value: 'database', label: '데이터베이스', icon: 'storage' },
  { value: 'hexagon', label: '준비 단계', icon: 'hexagon' },
  { value: 'entity', label: '엔티티', icon: 'table_chart' },
]
const colors = ['#3b82f6', '#10b981', '#f59e0b', '#a855f7', '#ef7187', '#06b6d4']
let drag: { id: string; x: number; y: number; startX: number; startY: number } | null = null

watch(() => props.modelValue, value => {
  if (value !== serializeVisualDocument(document.value)) document.value = parseVisualDocument(value) ?? createVisualDocument(props.kind)
})

function save() { emit('update:modelValue', serializeVisualDocument(document.value)) }
function nodeById(id: string) { return document.value.nodes.find(node => node.id === id) }
function parentId(id: string) { return document.value.edges.find(edge => edge.to === id)?.from }
function branchColor(id: string) {
  const root = document.value.nodes[0]?.id
  if (!root || id === root) return colors[0]
  let branch = id
  const visited = new Set<string>()
  while (parentId(branch) && parentId(branch) !== root && !visited.has(branch)) {
    visited.add(branch)
    branch = parentId(branch)!
  }
  const firstLevel = document.value.edges.filter(edge => edge.from === root).map(edge => edge.to)
  return colors[Math.max(0, firstLevel.indexOf(branch)) % colors.length]
}

const mindmapLayout = computed(() => {
  const positions = new Map<string, { x: number; y: number }>()
  const root = document.value.nodes[0]
  if (!root) return { positions, width: 1100, height: 700 }
  const children = new Map<string, string[]>()
  for (const edge of document.value.edges) children.set(edge.from, [...(children.get(edge.from) ?? []), edge.to])
  const orphanIds = document.value.nodes.slice(1).filter(node => !parentId(node.id)).map(node => node.id)
  children.set(root.id, [...(children.get(root.id) ?? []), ...orphanIds])
  let leaf = 0
  let maxDepth = 0
  const visited = new Set<string>()
  function place(id: string, depth: number): number {
    if (visited.has(id) || depth > 8) return leaf * 92 + 95
    visited.add(id)
    maxDepth = Math.max(maxDepth, depth)
    const childYs = (children.get(id) ?? []).filter(child => !visited.has(child)).map(child => place(child, depth + 1))
    const y = childYs.length ? (childYs[0]! + childYs[childYs.length - 1]!) / 2 : leaf++ * 92 + 95
    positions.set(id, { x: 55 + depth * 250, y })
    return y
  }
  place(root.id, 0)
  for (const node of document.value.nodes) if (!visited.has(node.id)) place(node.id, 1)
  return { positions, width: Math.max(1100, 55 + maxDepth * 250 + 200), height: Math.max(700, leaf * 92 + 100) }
})
const canvasWidth = computed(() => document.value.kind === 'mindmap' ? mindmapLayout.value.width : 1100)
const canvasHeight = computed(() => document.value.kind === 'mindmap' ? mindmapLayout.value.height : 700)
function position(id: string) { return document.value.kind === 'mindmap' ? mindmapLayout.value.positions.get(id) ?? { x: 0, y: 0 } : nodeById(id) ?? { x: 0, y: 0 } }
function mindmapPath(edge: VisualEdge) {
  const from = position(edge.from)
  const to = position(edge.to)
  const x1 = from.x + 160
  const x2 = to.x
  const y1 = from.y + 34
  const y2 = to.y + 34
  return `M ${x1} ${y1} C ${x1 + 65} ${y1}, ${x2 - 65} ${y2}, ${x2} ${y2}`
}
function selectNode(id: string) {
  if (props.readonly) return
  if (connecting.value && selectedId.value && selectedId.value !== id) {
    if (!document.value.edges.some(edge => edge.from === selectedId.value && edge.to === id)) {
      document.value.edges.push({ from: selectedId.value, to: id })
      save()
    }
    connecting.value = false
  }
  selectedId.value = id
}
function addMindmapNode(sibling: boolean) {
  if (props.readonly || document.value.nodes.length >= 100) return
  const root = document.value.nodes[0]
  const parent = sibling ? nodeById(parentId(selectedId.value ?? '') ?? '') ?? root : selectedNode.value ?? root
  if (!parent) return
  const id = `n-${Date.now()}-${document.value.nodes.length}`
  document.value.nodes.push({ id, text: '새 가지', x: 0, y: 0 })
  document.value.edges.push({ from: parent.id, to: id })
  selectedId.value = id
  save()
}
function addDiagramNode(shape: VisualShape, label: string) {
  if (props.readonly || document.value.nodes.length >= 100) return
  const count = document.value.nodes.length
  const id = `n-${Date.now()}-${count}`
  document.value.nodes.push({ id, text: shape === 'entity' ? '엔티티명\n속성 1\n속성 2' : label, shape, x: 110 + (count % 5) * 190, y: 100 + (Math.floor(count / 5) % 5) * 110 })
  selectedId.value = id
  save()
}
function removeSelected() {
  if (!selectedId.value || props.readonly) return
  const id = selectedId.value
  if (document.value.kind === 'mindmap') {
    if (id === document.value.nodes[0]?.id) return
    const parent = parentId(id)
    for (const edge of document.value.edges) if (edge.from === id && parent) edge.from = parent
  }
  document.value.nodes = document.value.nodes.filter(node => node.id !== id)
  document.value.edges = document.value.edges.filter(edge => edge.from !== id && edge.to !== id)
  selectedId.value = null
  save()
}
function updateText(value: string) { if (selectedNode.value) { selectedNode.value.text = value; save() } }
function startDrag(event: PointerEvent, id: string) {
  if (props.readonly || document.value.kind === 'mindmap') return
  const node = nodeById(id)
  if (!node) return
  drag = { id, x: node.x, y: node.y, startX: event.clientX, startY: event.clientY }
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}
function moveDrag(event: PointerEvent) {
  if (!drag) return
  const node = nodeById(drag.id)
  if (!node) return
  node.x = Math.max(0, Math.min(940, drag.x + event.clientX - drag.startX))
  node.y = Math.max(0, Math.min(630, drag.y + event.clientY - drag.startY))
}
function endDrag(event: PointerEvent) {
  if (!drag) return
  if ((event.currentTarget as HTMLElement).hasPointerCapture(event.pointerId)) (event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId)
  drag = null
  save()
}
</script>

<style scoped>
.visual-editor { border: 1px solid #cbd5e1; border-radius: 10px; background: #fff; color: #64748b; }
.visual-editor--dark { background: #172334; border-color: #42516a; color: #9fb2ce; }
.visual-editor__toolbar { border-bottom: 1px solid #d9e2ed; }
.visual-editor--dark .visual-editor__toolbar { border-color: #42516a; }
.visual-editor__scroll { overflow: auto; max-height: 680px; }
.visual-editor__canvas { position: relative; }
.visual-editor--diagram .visual-editor__canvas { background-image: linear-gradient(to right, rgba(118, 143, 178, .16) 1px, transparent 1px), linear-gradient(to bottom, rgba(118, 143, 178, .16) 1px, transparent 1px); background-size: 24px 24px; }
.visual-editor--mindmap .visual-editor__canvas { background: radial-gradient(circle at 15% 50%, rgba(59, 130, 246, .12), transparent 40%); }
.visual-editor__edges { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
.visual-editor__node { position: absolute; width: 160px; height: 68px; border: 2px solid #5b8def; border-radius: 10px; background: #eaf1ff; color: #1e3359; font: inherit; font-weight: 600; padding: 8px; cursor: grab; touch-action: none; overflow-wrap: anywhere; }
.visual-editor--dark .visual-editor__node { background: #253b5d; color: #e9f1ff; border-color: #78a5ff; }
.visual-editor__node-label { position: relative; z-index: 1; }
.visual-editor--mindmap .visual-editor__node { border-color: var(--branch-color); border-radius: 999px; background: color-mix(in srgb, var(--branch-color) 13%, white); cursor: pointer; }
.visual-editor--mindmap.visual-editor--dark .visual-editor__node { background: color-mix(in srgb, var(--branch-color) 28%, #172334); }
.visual-editor--mindmap .visual-editor__node--root { border-width: 3px; background: #2563eb; color: white; font-size: 17px; }
.visual-editor--mindmap.visual-editor--dark .visual-editor__node--root { background: #2563eb; color: white; }
.visual-editor__node--ellipse { border-radius: 50%; }
.visual-editor__node--diamond { transform: scale(.83) rotate(45deg); border-radius: 4px; }
.visual-editor__node--diamond .visual-editor__node-label { display: block; transform: rotate(-45deg); }
.visual-editor__node--parallelogram { clip-path: polygon(18% 0, 100% 0, 82% 100%, 0 100%); border: none; box-shadow: inset 0 0 0 2px #5b8def; }
.visual-editor__node--document { border-radius: 5px 5px 18px 18px; }
.visual-editor__node--database { border-radius: 50% / 18%; }
.visual-editor__node--hexagon { clip-path: polygon(18% 0, 82% 0, 100% 50%, 82% 100%, 18% 100%, 0 50%); border: none; box-shadow: inset 0 0 0 2px #5b8def; }
.visual-editor__node--entity { height: 110px; padding: 0; display: flex; flex-direction: column; text-align: left; border-radius: 5px; }
.visual-editor__entity-title { display: block; padding: 5px 8px; background: #4f75ba; color: white; }
.visual-editor__entity-fields { display: block; padding: 6px 8px; white-space: pre-line; font-size: 12px; font-weight: 400; overflow: auto; }
.visual-editor__node--selected { outline: 3px solid #f0b84b; outline-offset: 3px; }
.visual-editor__properties { border-top: 1px solid #cbd5e1; }
</style>
