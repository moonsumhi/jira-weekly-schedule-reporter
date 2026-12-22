<template>
  <div class="report-editor">
    <nav class="editor-nav" aria-label="편집 항목" :inert="busy">
      <button
        type="button"
        class="nav-item overview"
        :aria-pressed="!target"
        @click="choose('', $event)"
      >
        <q-icon name="description" size="18px" />
        보고 정보
        <q-icon v-if="overviewChanged" name="edit" size="15px" role="img" aria-label="저장 전" />
      </button>
      <template v-if="services.length">
        <div class="service-list">
          <h4>
            {{ sectionTitle }} <span>{{ services.length }}</span>
          </h4>
          <q-input
            v-if="searchable"
            v-model="search"
            outlined
            dense
            clearable
            placeholder="SR 번호, 서비스명, 제목"
            aria-label="배포 대상 SR 검색"
          >
            <template #prepend><q-icon name="search" /></template>
          </q-input>
          <div class="scroll">
            <button
              v-for="service in filtered"
              :key="service.scope"
              type="button"
              class="nav-item"
              :aria-pressed="service.scope === selection"
              :title="service.description"
              @click="choose(service.scope, $event)"
            >
              <span class="identity">
                <span class="ellipsis">{{ service.name }}</span>
                <small>{{ service.label }}</small>
              </span>
              <q-icon
                v-if="service.changed"
                name="edit"
                size="15px"
                role="img"
                aria-label="저장 전"
              />
              <q-icon v-else-if="service.scope === selection" name="chevron_right" size="18px" />
            </button>
            <p v-if="!filtered.length" role="status">검색 결과가 없습니다.</p>
          </div>
        </div>
        <q-select
          class="compact-services"
          dense
          outlined
          :model-value="target"
          :display-value="compactLabel"
          :hide-selected="searchable"
          :placeholder="searchable ? compactLabel : undefined"
          :options="filtered"
          :option-value="(s) => s.scope"
          :option-label="(s) => s.name + ' · ' + s.label"
          :use-input="searchable"
          :input-debounce="0"
          aria-label="배포 대상 SR"
          @filter="filterServices"
          @popup-hide="search = ''"
          @update:model-value="choose($event?.scope || '')"
        >
          <template #no-option
            ><q-item><q-item-section>검색 결과가 없습니다.</q-item-section></q-item></template
          >
        </q-select>
      </template>
    </nav>
    <div class="editor-body">
      <div v-if="target" class="system-info">
        <div class="system-heading">
          <div class="system-name">
            <h3>{{ target.name }}</h3>
            <span v-if="!expanded">{{ sharedText('category') || '구분 미입력' }}</span>
          </div>
          <button
            type="button"
            class="edit-common"
            :aria-expanded="expanded"
            @click="expanded = !expanded"
          >
            <q-icon :name="expanded ? 'expand_less' : 'edit'" size="16px" />
            {{ expanded ? '접기' : '공통 정보 수정' }}
          </button>
        </div>
        <div v-if="fields.plan && !expanded" class="system-facts">
          <span
            ><q-icon name="schedule" size="17px" aria-label="작업 시간" />{{
              sharedText('slot') || '작업 시간 미입력'
            }}</span
          >
          <span
            ><q-icon name="group" size="18px" aria-label="작업자" />{{
              sharedText('workers') || '작업자 미입력'
            }}</span
          >
        </div>
      </div>
      <template v-for="group in groups" :key="group.id">
        <DeploymentPlanContent
          v-if="group.id === 'content' && target"
          :key="target.scope"
          v-model:selected="selectedRequests[target.scope]"
          :requests="target.requests"
          :notes="notes"
          :saved="saved"
          :busy="busy"
          @update="(key, value) => emit('update', key, value)"
        />
        <section v-else :class="group.id">
          <header v-if="group.title">
            <h3>{{ group.title }}</h3>
            <span v-if="target && target.requests.length > 1">
              확인 담당자와 확인 결과는 이 서비스의 SR {{ target.requests.length }}건에 공통으로
              적용됩니다.
            </span>
          </header>
          <div class="editor-grid">
            <div v-for="f in group.fields" :key="f.key" :class="['entry', f.name]">
              <div class="field-heading">
                <label :for="'report-' + f.key">{{ f.title }}</label>
                <span
                  v-if="target && f.name === 'category' && !notes[f.key] && f.original"
                  class="automatic"
                >
                  {{ fields.plan ? '붙임 1 기준' : '계획서 기준' }}
                  <q-tooltip>배포계획서의 서비스 분류를 적용합니다.</q-tooltip>
                </span>
                <button
                  v-if="
                    target &&
                    notes[f.key] &&
                    (f.name === 'workers' || (f.original && notes[f.key] !== f.original))
                  "
                  type="button"
                  class="restore"
                  :aria-label="f.editorLabel + ' 원래 값으로 복원'"
                  :disabled="busy"
                  @click="restore(f.key)"
                >
                  <q-icon name="undo" size="15px" /> 복원
                  <q-tooltip max-width="300px"
                    >{{ f.original.slice(0, 140) || '비어 있음'
                    }}{{ f.original.length > 140 ? '…' : '' }}</q-tooltip
                  >
                </button>
              </div>
              <button
                v-if="f.name === 'workers'"
                :id="'report-' + f.key"
                class="worker-field"
                type="button"
                aria-label="작업자 선택"
                aria-haspopup="dialog"
                :disabled="busy"
                @click="emit('workers', f.key)"
              >
                <span>{{ (notes[f.key] || f.original || '').replace(/^—$/, '') || f.hint }}</span>
                <q-icon name="group_add" size="19px" />
              </button>
              <q-input
                v-else
                :for="'report-' + f.key"
                :model-value="cleared === f.key ? '' : notes[f.key] || f.original"
                :type="f.name === 'date' ? 'date' : 'textarea'"
                :autogrow="f.name !== 'date'"
                :aria-label="f.editorLabel"
                :placeholder="cleared === f.key ? '비워 두면 원래 값이 적용됩니다.' : f.hint"
                :disable="busy"
                maxlength="5000"
                outlined
                dense
                @update:model-value="(v) => update(f, String(v ?? ''))"
                @blur="cleared = ''"
              />
            </div>
          </div>
          <div v-if="group.id === 'general'" class="byline-preview">
            <span><q-icon name="visibility" size="16px" /> 문서 표기</span>
            <strong>{{ byline }}</strong>
          </div>
        </section>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import type { reportFields } from './deploymentReportFields';
import DeploymentPlanContent from './DeploymentPlanContent.vue';

type Fields = ReturnType<typeof reportFields>;
const props = defineProps<{
  fields: Fields;
  notes: Record<string, string>;
  saved: Record<string, string>;
  busy: boolean;
}>();
const selection = defineModel<string>('selection', { required: true });
const emit = defineEmits<{ update: [key: string, value: string]; workers: [key: string] }>();
const search = ref<string | null>('');
const cleared = ref('');
const changed = (f: Fields['overview'][number]) =>
  f.imagesChanged || (props.notes[f.key] || '') !== (props.saved[f.key] || '');
const overviewChanged = computed(() => props.fields.overview.some(changed));
const sectionTitle = '시스템별 내용';
const services = computed(() =>
  props.fields.services.map((s) => ({
    ...s,
    name: props.notes['service' + s.scope]?.trim() || s.name,
    changed: s.fields.some(changed),
  })),
);
const target = computed(() => services.value.find((s) => s.scope === selection.value));
const expanded = ref(false);
const selectedRequests = ref<Record<string, string>>({});
watch(selection, () => {
  expanded.value = false;
  cleared.value = '';
});
function sharedText(name: string) {
  const field = target.value?.common.find((f) => f.name === name);
  return field ? (props.notes[field.key] || field.original).trim().split(/\n+/).join(' · ') : '';
}
const byline = computed(() => {
  const { date, writer } = props.notes;
  const day = date ? date.replaceAll('-', '.') + '.' : '';
  return [day, writer?.trim()].filter(Boolean).join(' ') || '보고일과 작성자를 입력하세요.';
});
const compactLabel = computed(() =>
  target.value
    ? target.value.name + ' · ' + target.value.label
    : sectionTitle + ' (' + services.value.length + ')',
);
const searchable = computed(() => services.value.length > 5);
const filtered = computed(() => {
  const term = searchable.value && search.value?.trim().toLowerCase();
  if (!term) return services.value;
  return services.value.filter(({ name, members, description }) =>
    [name, description, ...members.map((item) => item.system)].some((v) =>
      v?.toLowerCase().includes(term),
    ),
  );
});
function filterServices(value: string, update: (fn: () => void) => void) {
  update(() => {
    search.value = value;
  });
}

const groups = computed(() => {
  const system = target.value;
  if (!system) {
    return [{ id: 'general', title: '보고 정보', fields: props.fields.overview }];
  }
  const sections = [{ id: 'content', title: '', fields: [] as Fields['overview'] }];
  if (expanded.value) sections.unshift({ id: 'common-fields', title: '', fields: system.common });
  const active =
    system.requests.find((r) => r.srId === selectedRequests.value[system.scope]) ??
    system.requests[0];
  if (active?.worker) {
    sections.push({
      id: 'service-fields',
      title: '작업자 및 담당자 확인',
      fields: [active.worker, ...system.confirmation],
    });
  }
  return sections;
});

async function choose(id: string, event?: MouseEvent) {
  selection.value = id;
  const term = search.value?.trim().toLowerCase();
  if (term && id) {
    const service = services.value.find((s) => s.scope === id);
    const match = service?.requests.find((r) =>
      (r.srNo + ' ' + r.title).toLowerCase().includes(term),
    );
    if (match) selectedRequests.value[id] = match.srId;
  }
  if (event?.detail === 0) {
    // Keyboard users can start editing without tabbing through the remaining SRs.
    await nextTick();
    if (target.value) {
      document.querySelector<HTMLElement>('.report-editor .edit-common')?.focus();
      return;
    }
    document.getElementById('report-date')?.focus();
  }
}
function update(field: Fields['overview'][number], value: string) {
  // Allow select-all and retyping without the original reappearing while the field is focused.
  cleared.value = !value && field.original ? field.key : '';
  emit('update', field.key, value === field.original ? '' : value);
}
function restore(key: string) {
  cleared.value = '';
  emit('update', key, '');
  document.getElementById('report-' + key)?.focus();
}
</script>

<style scoped lang="scss">
.report-editor {
  container-type: inline-size;
  display: grid;
  grid-template-columns: clamp(208px, 22%, 272px) minmax(0, 1fr);
  border-bottom: 1px solid var(--dep-line);
}
.editor-nav {
  background: var(--bo-surface-subtle);
  border-right: 1px solid var(--dep-line);
  padding: 16px 12px;
  min-width: 0;
}
.nav-item,
.restore {
  display: flex;
  align-items: center;
  gap: 8px;
  background: transparent;
  color: var(--bo-secondary);
  border: 0;
  border-radius: var(--bo-control-radius);
  cursor: pointer;
}
.nav-item {
  padding: 9px 12px;
  text-align: left;
  width: 100%;
  min-height: 40px;
  font: inherit;
  font-weight: 600;
  &:hover {
    background: var(--bo-surface);
  }
  &:focus-visible {
    outline-offset: -2px;
  }
  &[aria-pressed='true'] {
    color: var(--bo-accent-ink);
    background: var(--bo-accent-soft);
  }
  .q-icon:not(:first-child) {
    margin-left: auto;
  }
}
.identity {
  display: grid;
  min-width: 0;
  gap: 2px;
  small {
    font-size: 12px;
    color: var(--dep-muted);
    font-weight: 450;
  }
}
.service-list {
  margin-top: 12px;
  border-top: 1px solid var(--dep-line);
  h4 {
    margin: 16px 12px 6px;
    color: var(--dep-muted);
    font-size: 13px;
    font-weight: 600;
    line-height: 20px;
    span {
      margin-left: 4px;
      font-variant-numeric: tabular-nums;
    }
  }
  .q-field {
    font-size: 13px;
    margin: 8px 0;
  }
  .scroll {
    max-height: 248px;
    scrollbar-width: thin;
    scrollbar-color: var(--bo-border-strong) transparent;
  }
  p {
    color: var(--dep-muted);
    font-size: 13px;
    margin: 16px 12px;
  }
}
.compact-services {
  display: none;
}
.editor-body {
  container-type: inline-size;
  min-width: 0;
  padding: 20px 24px 24px;
}
.system-info,
.common-fields {
  padding-bottom: 16px;
}
.system-info:has(+ .plan-content),
.common-fields {
  border-bottom: 1px solid var(--dep-line);
  margin-bottom: 16px;
}
.system-heading,
.system-name,
.system-facts,
.system-facts span,
.edit-common,
.automatic,
.byline-preview,
.byline-preview span {
  display: flex;
  align-items: center;
}
.system-heading {
  justify-content: space-between;
  gap: 12px;
  h3 {
    font-size: 18px;
    letter-spacing: -0.3px;
    line-height: 1.45;
  }
}
.system-name {
  gap: 4px 12px;
  flex-wrap: wrap;
  min-width: 0;
  span {
    color: var(--bo-muted);
    font-size: 13px;
    overflow-wrap: anywhere;
  }
}
.edit-common {
  font-size: 13px;
  font-weight: 550;
  gap: 6px;
  padding: 0 10px;
  min-height: 34px;
  flex: none;
  cursor: pointer;
  background: var(--bo-surface);
  color: var(--bo-secondary);
  border: 1px solid var(--bo-border-strong);
  border-radius: var(--bo-control-radius);
  &:hover {
    background: var(--bo-surface-subtle);
  }
}
.system-facts {
  margin-top: 8px;
  gap: 6px 20px;
  flex-wrap: wrap;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  color: var(--bo-secondary);
  span {
    gap: 6px;
    align-items: flex-start;
    overflow-wrap: anywhere;
    line-height: 20px;
  }
  .q-icon {
    color: var(--bo-muted);
    margin-top: 1px;
  }
}
.common-fields .editor-grid {
  grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
}
.common-fields .field-heading {
  min-height: 28px;
}
.automatic {
  gap: 4px;
  color: var(--bo-muted);
  font-size: 12px;
}
.byline-preview {
  flex-wrap: wrap;
  margin-top: 20px;
  border-top: 1px solid var(--dep-line);
  padding-top: 16px;
  gap: 8px 16px;
  color: var(--bo-muted);
  font-size: 13px;
  span {
    gap: 6px;
  }
  strong {
    font-weight: 550;
    color: var(--bo-secondary);
    overflow-wrap: anywhere;
  }
}
section + section {
  margin-top: 20px;
}
header,
.field-heading {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  column-gap: 12px;
  color: var(--dep-muted);
  font-size: 13px;
}
header {
  margin-bottom: 12px;
  row-gap: 4px;
}
h3 {
  margin: 0;
  color: var(--bo-text);
  font-size: 16px;
  font-weight: 700;
  line-height: 24px;
  overflow-wrap: anywhere;
}
.editor-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 16px;
}
.general .editor-grid {
  grid-template-columns: minmax(170px, 1fr) minmax(0, 2fr);
}
.service-fields .editor-grid {
  grid-template-columns: minmax(0, 1fr) minmax(0, 0.8fr) minmax(0, 1.2fr);
}
.entry {
  min-width: 0;
}
.field-heading {
  margin-bottom: 5px;
  min-height: 22px;
  column-gap: 4px;
  label {
    color: var(--bo-secondary);
    font-weight: 600;
    cursor: text;
  }
}
.restore {
  color: var(--bo-accent-ink);
  font-size: 12px;
  font-weight: 600;
  gap: 2px;
  padding: 2px 4px;
  &:hover {
    background: var(--bo-accent-soft);
  }
  &:disabled {
    cursor: default;
    opacity: 0.6;
  }
}
.entry :deep(textarea.q-field__native) {
  line-height: 21px;
  padding-block: 7px;
  max-height: 200px;
  overflow-y: auto;
}
.worker-field {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: 56px;
  padding: 7px 12px;
  text-align: left;
  border: 1px solid var(--bo-border-strong);
  border-radius: var(--bo-control-radius);
  color: var(--bo-text);
  background: var(--bo-surface);
  cursor: pointer;
  span {
    white-space: pre-line;
    overflow-wrap: anywhere;
    line-height: 21px;
    max-height: 185px;
    overflow: auto;
  }
  .q-icon {
    color: var(--bo-accent-ink);
  }
  &:hover,
  &:focus-visible {
    border-color: var(--q-primary);
  }
}
.check {
  :deep(textarea.q-field__native) {
    min-height: 56px;
  }
}
@container (min-width: 511px) {
  .slot,
  .reviewer {
    :deep(textarea.q-field__native) {
      min-height: 56px;
    }
  }
}
@container (max-width: 740px) {
  .service-fields .editor-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    .check {
      grid-column: 1 / -1;
    }
  }
}
@container (max-width: 760px) {
  .editor-nav,
  .editor-body {
    grid-column: 1 / -1;
  }
  .editor-nav {
    display: flex;
    padding: 12px var(--dep-pad);
    gap: 8px;
    border-right: 0;
    border-bottom: 1px solid var(--dep-line);
    .overview {
      width: auto;
      flex: none;
    }
  }
  .editor-body {
    padding-inline: var(--dep-pad);
  }
  .compact-services {
    display: flex;
    min-width: 0;
    flex: 1;
    font-size: 13px;
    :deep(input::placeholder) {
      color: var(--bo-text);
    }
    :deep(input),
    :deep(.q-field__native > span) {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
  }
  .service-list {
    display: none;
  }
}
@container (max-width: 510px) {
  .system-heading {
    align-items: flex-start;
    h3 {
      font-size: 16px;
    }
  }
  .system-facts {
    flex-direction: column;
    align-items: flex-start;
  }
  .edit-common {
    padding-inline: 8px;
  }
  .editor-nav .overview {
    padding-inline: 8px;
    font-size: 13px;
  }
  .editor-nav .overview .q-icon:first-child {
    display: none;
  }
  .editor-body {
    padding-block: 16px;
  }
  .editor-grid,
  .general .editor-grid,
  .common-fields .editor-grid,
  .service-fields .editor-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .entry {
    grid-column: 1 / -1;
  }
}
</style>
