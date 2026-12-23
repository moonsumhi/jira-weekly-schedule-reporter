<template>
  <q-dialog :model-value="true" maximized @hide="$emit('close')">
    <q-card class="excel-history" :class="{ night: $q.dark.isActive }">
      <header class="row items-center no-wrap q-gutter-x-sm">
        <q-icon name="table_chart" color="teal" size="27px" />
        <div class="col ellipsis"><b>{{ title }}</b><div class="text-caption">v{{ version }} · {{ stamp }} · 읽기 전용</div></div>
        <q-btn-toggle v-if="grid.hasCurrent" v-model="mode" unelevated no-caps toggle-color="teal"
          :options="[{label: '선택 버전 v' + version, value: 2}, {label:'현재 저장본',value:3}]" />
        <q-btn flat round icon="close" aria-label="미리보기 닫기" @click="$emit('close')" />
      </header>
      <div v-if="grid.truncated" class="q-pa-sm text-caption" role="status">
        대용량 문서의 일부만 표시합니다. 최대 20개 시트, 시트당 2,000행·100열, 전체 30,000셀·150만 자 범위에서 비교합니다.
      </div>
      <div v-if="sheet" class="workspace">
        <section class="viewer">
          <div class="formula row no-wrap items-center">
            <b>{{ address(row, col) }}</b><span class="col">{{ selected?.[mode] ?? '빈 셀' }}</span>
          </div>
          <div ref="pane" class="pane">
            <table>
              <thead><tr><th></th><th v-for="x in columns" :key="x">{{ letter(x) }}</th></tr></thead>
              <tbody><tr v-for="y in rows" :key="y"><th>{{ y }}</th>
                <td v-for="x in columns" :key="x" :class="[status(lookup.get(y * 101 + x)), {active: row === y && col === x}]"
                  :title="lookup.get(y * 101 + x)?.[mode] ?? ''" @click="row = y; col = x">{{ lookup.get(y * 101 + x)?.[mode] }}</td>
              </tr></tbody>
            </table>
          </div>
          <div class="row items-center q-px-sm controls">
            <q-btn flat dense icon="chevron_left" aria-label="이전 열" :disable="col <= 12" @click="jump(row,columns[0]! - 12)" />
            {{ letter(columns[0]!) }}–{{ letter(columns[columns.length-1]!) }}
            <q-btn flat dense icon="chevron_right" aria-label="다음 열" :disable="columns[columns.length-1]! >= maxCol" @click="jump(row,columns[0]! + 12)" />
            <q-space />
            <q-btn flat dense icon="keyboard_arrow_up" aria-label="이전 행" :disable="row <= 50" @click="jump(rows[0]! - 50,col)" />
            {{ rows[0] }}–{{ rows[rows.length-1] }}행
            <q-btn flat dense icon="keyboard_arrow_down" aria-label="다음 행" :disable="rows[rows.length-1]! >= maxRow" @click="jump(rows[0]! + 50,col)" />
          </div>
          <nav><button v-for="(s,i) in grid.sheets" :key="s.name" :class="{chosen: i===index}" @click="selectSheet(i)">
            {{ s.name }} <small v-if="grid.hasCurrent">{{ !s.inVersion ? '추가' : !s.inCurrent ? '삭제' : '' }} {{ counts[i] || '' }}</small>
          </button></nav>
        </section>
        <aside>
          <div class="q-pa-md"><b>변경 셀 {{ changes.length.toLocaleString() }}개</b>
            <div class="text-caption">선택한 시트 · 값과 수식 기준</div></div>
          <div v-if="!grid.hasCurrent" class="q-pa-md">현재 저장본이 없어 선택 버전만 표시합니다.</div>
          <div v-else-if="!changes.length" class="q-pa-md">표시 범위에서 달라진 셀이 없습니다.</div>
          <template v-else>
            <div class="pair labels"><span>v{{ version }}</span><span>현재 저장본</span></div>
            <div class="scroll col">
              <button v-for="cell in changes.slice((page-1)*50,page*50)" :key="address(cell[0],cell[1])"
                :class="['change', {chosen: selected===cell}]" @click="jump(cell[0],cell[1])">
                <b>{{ address(cell[0],cell[1]) }}</b>
                <small :class="status(cell)">{{ cell[2]===null?'추가':cell[3]===null?'삭제':'변경' }}</small>
                <span class="pair"><span>{{ cell[2] ?? '빈 셀' }}</span><span>{{ cell[3] ?? '빈 셀' }}</span></span>
              </button>
            </div>
            <q-pagination v-if="changes.length>50" v-model="page" class="q-pa-sm" :max="Math.ceil(changes.length/50)" :max-pages="4" direction-links />
          </template>
        </aside>
      </div>
      <div v-else class="q-pa-lg">표시할 시트가 없습니다.</div>
    </q-card>
  </q-dialog>
</template>
<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import type { ExcelHistoryGrid, HistoryCell } from 'src/services/drive'
const props = defineProps<{grid: ExcelHistoryGrid; version: number; title: string; stamp: string}>()
defineEmits<{ close: [] }>()
const mode = ref<2|3>(2)
const pane = ref<HTMLElement>()
const row = ref(1), col = ref(1), page = ref(1)
const counts = computed(() => props.grid.sheets.map(s => s.cells.filter(c => status(c)).length))
const index = ref(Math.max(0,counts.value.findIndex(n => n > 0)))
const sheet = computed(() => props.grid.sheets[index.value])
const cells = computed(() => sheet.value?.cells ?? [])
const changes = computed(() => cells.value.filter(c => status(c)))
const lookup = computed(() => new Map(cells.value.map(c => [c[0]*101+c[1],c])))
const selected = computed(() => lookup.value.get(row.value*101+col.value))
const maxRow = computed(() => cells.value.reduce((n,c)=>Math.max(n,c[0]),30))
const maxCol = computed(() => cells.value.reduce((n,c)=>Math.max(n,c[1]),12))
function status(c?: HistoryCell) {
  if (!props.grid.hasCurrent || !c || c[2]===c[3]) return ''
  return c[2]===null ? 'added' : c[3]===null ? 'removed' : 'modified'
}
function letter(x:number):string {
  return (x>26 ? letter(Math.floor((x-1)/26)) : '') + String.fromCharCode(65+(x-1)%26)
}
function address(y:number,x:number){return letter(x)+y}
function block(at:number,size:number,max:number) {
  const start=Math.floor((at-1)/size)*size
  return Array.from({length:Math.min(size,max-start)},(_,i)=>start+i+1)
}
const rows=computed(()=>block(row.value,50,maxRow.value))
const columns=computed(()=>block(col.value,12,maxCol.value))
function jump(y:number,x:number) {
  row.value=y
  col.value=x
  void nextTick(()=>pane.value?.querySelector('td.active')?.scrollIntoView({block:'center',inline:'center'}))
}
function selectSheet(i:number) {
  index.value=i
  page.value=1
  const first=changes.value[0] ?? cells.value[0]
  jump(first?.[0] ?? 1,first?.[1] ?? 1)
}
selectSheet(index.value)
</script>
<style scoped>
.excel-history {--line:#d4dfe6;--soft:#f1f5f8;--paper:#fff;--accent:#007865;--pick:#ddf6ef;display:flex;flex-direction:column;background:var(--paper);color:#21344a;font-size:14px}
.night {--line:#405169;--soft:#202d40;--paper:#152032;--accent:#63dfc5;--pick:#15433f;color:#e4ecfa}
header,.formula,.controls,.change,.labels {border-bottom:1px solid var(--line)}
header {padding:12px 18px}
.workspace {display:grid;grid-template-columns:minmax(0,1fr) clamp(300px,25vw,440px);min-height:0;flex:1}
.viewer,aside {display:flex;flex-direction:column;min-width:0;min-height:0}
aside {border-left:1px solid var(--line)}
.formula b {padding:10px 18px;color:var(--accent)}
.formula span {white-space:pre-wrap;overflow:auto;max-height:95px;overflow-wrap:anywhere}
.pane {overflow:auto;flex:1}
table {table-layout:fixed;border-spacing:0;width:100%;min-width:1380px}
td,th {border-right:1px solid var(--line);border-bottom:1px solid var(--line);height:34px;padding:5px 9px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
th {position:sticky;background:var(--soft);font-weight:500}
thead th {top:0;z-index:2}
th:first-child {left:0;width:50px}
thead th:first-child {z-index:3}
td {cursor:pointer;scroll-margin:38px 55px}
.active {outline:2px solid var(--accent);outline-offset:-2px}
.modified {background:#ffefbc;color:#774300}
.added {background:#d5f7ea;color:#096347}
.removed {background:#ffe2e1;color:#9a2727}
.night .modified {background:#554222;color:#ffe396}
.night .added {background:#12463e;color:#98f4ce}
.night .removed {background:#592f3a;color:#ffc4c4}
nav {display:flex;overflow:auto;background:var(--soft)}
button {background:transparent;color:inherit;border:0;font:inherit;cursor:pointer}
nav button {padding:12px 20px;white-space:nowrap;border-right:1px solid var(--line)}
button:hover,.labels {background:var(--soft)}
button.chosen {background:var(--pick);box-shadow:inset 3px 0 var(--accent)}
.change {display:block;width:100%;padding:11px 16px;text-align:left;border-bottom:1px solid var(--line)}
.change small {margin-left:8px;border-radius:4px;padding:2px 6px}
.pair {display:grid;grid-template-columns:1fr 1fr;gap:15px;white-space:pre-wrap;overflow-wrap:anywhere;margin-top:6px}
.labels {padding:8px 16px;font-weight:600}
@media(max-width:760px){.workspace{grid-template-columns:1fr;grid-template-rows:60% 40%}header{flex-wrap:wrap;padding:6px}aside{border-top:1px solid var(--line)}}
</style>
