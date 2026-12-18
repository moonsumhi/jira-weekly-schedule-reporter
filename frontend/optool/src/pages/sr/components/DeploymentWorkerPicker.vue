<template>
  <q-dialog v-model="open" aria-labelledby="worker-picker-title" @hide="emit('close')">
    <q-card class="worker-picker">
      <header>
        <div>
          <h3 id="worker-picker-title">작업자 선택</h3>
          <div class="scope">{{ title }}</div>
        </div>
        <q-btn flat dense round icon="close" aria-label="닫기" v-close-popup />
      </header>
      <section class="selection">
        <q-input
          v-model="query"
          outlined
          dense
          autofocus
          clearable
          placeholder="이름 또는 팀명 검색"
          aria-label="이름 또는 팀명 검색"
        >
          <template #prepend><q-icon name="search" size="20px" /></template>
        </q-input>
        <div class="chosen-label">
          <strong aria-live="polite">선택한 작업자 {{ selected.length }}명</strong>
          <button v-if="selected.length" type="button" @click="selected = []">전체 해제</button>
        </div>
        <div v-if="selected.length" class="chosen">
          <button
            v-for="user in selected"
            :key="user.id"
            type="button"
            :aria-label="user.label + ' 선택 해제'"
            @click="remove(user.id)"
          >
            {{ user.label }}
            <q-icon name="close" size="14px" />
          </button>
        </div>
        <p v-if="unmatched.length" class="notice">
          적용하면 기존 표기 중 계정을 확인할 수 없는 작업자는 제외됩니다.
          <span>{{ unmatched.join(' · ') }}</span>
        </p>
      </section>
      <div ref="list" class="user-list" role="group" aria-label="백오피스 사용자">
        <div v-if="loading" class="status" role="status">
          <q-spinner /> 목록을 불러오는 중입니다.
        </div>
        <div v-else-if="failed" class="status" role="alert">
          사용자 목록을 불러오지 못했습니다.
          <q-btn flat dense label="다시 시도" color="primary" @click="load" />
        </div>
        <div v-else-if="!visible.length" class="status" role="status">
          {{ query ? '검색 결과가 없습니다.' : '선택할 수 있는 사용자가 없습니다.' }}
        </div>
        <label v-for="user in visible" :key="user.id" class="user">
          <input v-model="selected" type="checkbox" :value="user" :aria-label="user.label" />
          <span>
            <strong>{{ user.name }}</strong>
            <small v-if="duplicates.has(user.label)">{{ user.email }}</small>
          </span>
          <span class="team">{{ user.team }}</span>
        </label>
      </div>
      <footer>
        <q-btn flat label="취소" v-close-popup />
        <q-btn
          unelevated
          color="primary"
          label="적용"
          :disable="
            loading || failed || !choices.length || (!selected.length && !!unmatched.length)
          "
          @click="apply"
        />
      </footer>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { listPmUsers } from 'src/services/pm/users';
import { matchWorkers, workerChoices, type WorkerChoice } from './deploymentReportFields';

const props = defineProps<{ title: string; text: string; ids: string[] | undefined }>();
const emit = defineEmits<{ close: []; apply: [users: WorkerChoice[]] }>();
const open = ref(true);
const loading = ref(true);
const failed = ref(false);
const choices = ref<WorkerChoice[]>([]);
const selected = ref<WorkerChoice[]>([]);
const unmatched = ref<string[]>([]);
const query = ref<string | null>('');
const list = ref<HTMLElement>();
const normalize = (value: string) => value.replace(/\s+/g, '').toLowerCase();
const visible = computed(() => {
  const term = normalize(query.value || '');
  return term
    ? choices.value.filter((u) => normalize(u.team + u.name).includes(term))
    : choices.value;
});
const duplicates = computed(() => {
  const seen = new Set<string>();
  const repeated = new Set<string>();
  for (const user of choices.value) {
    if (seen.has(user.label)) repeated.add(user.label);
    seen.add(user.label);
  }
  return repeated;
});
watch(query, () => list.value?.scrollTo(0, 0));

async function load() {
  loading.value = true;
  failed.value = false;
  try {
    choices.value = workerChoices(await listPmUsers());
    const byId = new Map(choices.value.map((user) => [user.id, user]));
    const lines = props.text.split('\n').filter((line) => line && line !== '—');
    const ids = props.ids ?? matchWorkers(choices.value, props.text);
    selected.value = ids.flatMap((id) => byId.get(id) ?? []);
    unmatched.value = lines.filter((line, i) =>
      props.ids
        ? !byId.has(props.ids[i]!)
        : !selected.value.some((u) => u.name === line || u.label === line),
    );
  } catch {
    failed.value = true;
  } finally {
    loading.value = false;
  }
}
onMounted(load);
function remove(id: string) {
  selected.value = selected.value.filter((user) => user.id !== id);
}
function apply() {
  emit('apply', selected.value);
  open.value = false;
}
</script>

<style scoped lang="scss">
.worker-picker {
  width: 480px;
  max-width: calc(100vw - 24px);
  max-height: min(86dvh, 664px);
  display: flex;
  flex-direction: column;
  color: var(--bo-text);
  background: var(--bo-surface);
}
header,
footer,
.chosen-label,
.chosen,
.user,
.status {
  display: flex;
  align-items: center;
  gap: 8px;
}
header,
.chosen-label {
  justify-content: space-between;
}
header {
  padding: 16px 16px 14px 20px;
  align-items: flex-start;
  h3 {
    font-size: 18px;
    font-weight: 700;
    line-height: 1.5;
    margin: 0;
  }
}
.scope,
small,
.team,
.status {
  font-size: 13px;
  color: var(--bo-secondary);
  overflow-wrap: anywhere;
}
.selection {
  padding: 0 20px 12px;
  border-bottom: 1px solid var(--bo-border);
}
.chosen-label {
  min-height: 26px;
  margin-top: 12px;
  font-size: 13px;
  button {
    background: none;
    border: 0;
    color: var(--bo-secondary);
    cursor: pointer;
  }
}
.chosen {
  flex-wrap: wrap;
  max-height: min(100px, 16vh);
  overflow: auto;
  gap: 6px;
  padding-top: 5px;
  button {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4px 8px;
    min-height: 28px;
    font-size: 12px;
    border-radius: var(--bo-control-radius);
    border: 0;
    color: var(--bo-accent-ink);
    background: var(--bo-accent-soft);
    cursor: pointer;
  }
}
.notice {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--bo-secondary);
  span {
    display: block;
    max-height: 42px;
    overflow: auto;
  }
}
.user-list {
  min-height: 96px;
  height: 320px;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.user {
  padding: 9px 20px;
  min-height: 44px;
  gap: 12px;
  cursor: pointer;
  input {
    width: 17px;
    height: 17px;
    accent-color: var(--q-primary);
    flex-shrink: 0;
  }
  &:hover,
  &:focus-within {
    background: var(--bo-surface-subtle);
  }
  &:has(:checked) {
    color: var(--bo-accent-ink);
    background: var(--bo-accent-soft);
  }
  small {
    display: block;
  }
  .team {
    margin-left: auto;
  }
}
.status {
  justify-content: center;
  min-height: 96px;
  padding: 16px;
}
footer {
  padding: 12px 16px;
  justify-content: flex-end;
  border-top: 1px solid var(--bo-border);
}
</style>
