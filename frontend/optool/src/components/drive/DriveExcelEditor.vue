<template>
  <div class="q-pa-md">
    <q-btn color="primary" icon="table_chart" :label="viewOnly ? '엑셀 보기' : '엑셀 편집'" @click="openEditor" />
    <span class="text-caption text-grey-7 q-ml-sm">XLSX 문서를 열어 공동 편집하고 자동 저장합니다.</span>
    <q-dialog v-model="visible" maximized @hide="closeEditor">
      <q-card class="column no-wrap" :class="$q.dark.isActive ? 'bg-dark text-white' : 'bg-white text-dark'">
        <q-card-section class="row items-center q-py-sm">
          <div class="text-subtitle1 text-weight-medium">{{ viewOnly ? '엑셀 보기' : '엑셀 편집' }}</div>
          <q-space />
          <q-btn flat round dense icon="close" aria-label="닫기" v-close-popup />
        </q-card-section>
        <q-separator />
        <div v-if="error" class="q-pa-md text-negative">{{ error }}</div>
        <div v-else-if="loading" class="q-pa-md">엑셀 편집기를 불러오는 중...</div>
        <div :id="editorId" class="col" style="min-height: 0" />
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from 'boot/axios'

type Editor = { destroyEditor: () => void }
type EditorConstructor = new (id: string, config: Record<string, unknown>) => Editor
declare global { interface Window { DocsAPI?: { DocEditor: EditorConstructor } } }

const props = defineProps<{ documentId: string; viewOnly?: boolean; autoOpen?: boolean }>()
const emit = defineEmits<{ closed: [] }>()
const visible = ref(false)
const loading = ref(false)
const error = ref('')
const editorId = `drive-excel-${Math.random().toString(36).slice(2)}`
let editor: Editor | undefined

function loadScript(url: string): Promise<void> {
  if (window.DocsAPI?.DocEditor) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = url
    script.onload = () => window.DocsAPI?.DocEditor
      ? resolve() : reject(new Error('엑셀 편집기 API를 찾을 수 없습니다.'))
    script.onerror = () => reject(new Error('ONLYOFFICE 서버에 연결할 수 없습니다.'))
    document.head.appendChild(script)
  })
}

async function openEditor() {
  if (visible.value) return
  visible.value = true
  loading.value = true
  error.value = ''
  try {
    const response = await api.get<{ scriptUrl: string; config: Record<string, unknown> }>(
      `/drive/documents/${props.documentId}/excel/config`,
      { params: { view_only: Boolean(props.viewOnly) } },
    )
    await loadScript(response.data.scriptUrl)
    await nextTick()
    if (!visible.value || !window.DocsAPI?.DocEditor) return
    editor = new window.DocsAPI.DocEditor(editorId, response.data.config)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '엑셀 편집기를 열지 못했습니다.'
  } finally {
    loading.value = false
  }
}

function closeEditor() {
  editor?.destroyEditor()
  editor = undefined
  emit('closed')
}

onBeforeUnmount(closeEditor)
onMounted(() => { if (props.autoOpen) void openEditor() })
</script>
