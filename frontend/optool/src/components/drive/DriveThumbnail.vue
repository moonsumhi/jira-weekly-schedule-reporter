<template>
  <div v-intersection="onVisible" class="thumbnail">
    <table v-if="rows.length"><tbody><tr v-for="(line,i) in rows" :key="i">
      <td v-for="(cell,j) in line" :key="j">{{ cell }}</td>
    </tr></tbody></table>
    <svg v-else-if="graph" :viewBox="box" width="100%" height="100%">
      <line v-for="(edge,i) in links" :key="i" :x1="edge.from.x" :x2="edge.to.x" :y1="edge.from.y" :y2="edge.to.y" stroke="#8ba6ce" stroke-width="5" />
      <g v-for="n in graph.nodes" :key="n.id" :transform="'translate('+n.x+','+n.y+')'">
        <rect x="-100" y="-36" width="200" height="72" :rx="graph.kind==='mindmap'?36:8" fill="#d6e6ff" stroke="#6796dd" stroke-width="2" />
        <text text-anchor="middle" dy="8" font-size="23" fill="#153361">{{ n.text.slice(0,8) }}</text>
      </g>
    </svg>
    <div v-else-if="doc.kind==='archive'" class="archive-preview"><q-icon name="folder_zip" size="52px" color="amber-8" /><span class="ellipsis">{{ doc.fileName || doc.title }}</span></div>
    <div v-else class="excerpt">{{ text.slice(0,300) || (busy ? '불러오는 중…' : '미리볼 내용이 없습니다.') }}</div>
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { api } from 'boot/axios'
import type { DriveDocument } from 'src/services/drive'
import { parseVisualDocument } from './visualDocument'
const props = defineProps<{doc:DriveDocument; text:string}>()
const graph = computed(()=> ['mindmap','diagram'].includes(props.doc.kind) ? parseVisualDocument(props.doc.content) : null)
const links = computed(()=>{
  const nodes = new Map(graph.value?.nodes.map(n=>[n.id,n]))
  return graph.value?.edges.flatMap(e=>{
    const from=nodes.get(e.from), to=nodes.get(e.to)
    return from && to ? [{from,to}] : []
  })
})
const box = computed(()=>{
  const nodes=graph.value?.nodes || []
  const xs=nodes.map(n=>n.x), ys=nodes.map(n=>n.y)
  if(!xs.length) return '0 0 1 1'
  return [Math.min(...xs)-112,Math.min(...ys)-52, Math.max(...xs)-Math.min(...xs)+224, Math.max(...ys)-Math.min(...ys)+104].join(' ')
})
const busy=ref(false)
const rows=ref<string[][]>([])
function onVisible(entry: IntersectionObserverEntry) {
  if(!entry.isIntersecting || props.doc.kind!=='excel') return
  busy.value=true
  void api.get<string[][]>('/drive/documents/'+props.doc.id+'/excel/thumbnail')
    .then(r=>{rows.value=r.data}).catch(()=>{rows.value=[]}).finally(()=>{busy.value=false})
  return false
}
</script>
<style scoped>
.thumbnail {height:144px;background:var(--paper);border-radius:7px;overflow:hidden;grid-column:1/-1;grid-row:2;pointer-events:none}
.excerpt {margin:16px;font-size:12px;line-height:1.6;overflow-wrap:anywhere;white-space:pre-line;display:-webkit-box;-webkit-line-clamp:6;-webkit-box-orient:vertical;overflow:hidden}
table {width:100%;height:100%;table-layout:fixed;border-collapse:collapse;font-size:10px}
td {height:20px;line-height:16px;border:1px solid var(--rule);padding:0 4px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
tr:first-child {background:#20aa8222;font-weight:600}
.archive-preview {display:grid;place-content:center;justify-items:center;gap:8px;height:100%;font-size:12px}
.archive-preview span {max-width:180px}
</style>
