<template>
  <q-page class="resource-page bo-page">
    <header class="resource-header bo-page-heading">
      <div>
        <h1 class="bo-page-title">자원 점검</h1>
        <p class="bo-page-description">서버별 자원 사용량과 점검 결과, 조치 진행 상태를 확인합니다.</p>
      </div>
      <div class="resource-actions bo-page-actions">
        <q-btn
          v-if="auth.me?.isAdmin && canWrite"
          flat no-caps color="grey-8" icon="drive_file_rename_outline"
          label="자산 호스트명 변경"
          :disable="busy || !data?.source"
          @click="hostnameOpen = true"
        />
        <q-btn
          v-if="canWrite"
          flat
          no-caps
          color="grey-8"
          icon="tune"
          label="정기 점검 서버 설정"
          :disable="busy"
          @click="targetsOpen = true"
        />
        <q-btn
          v-if="canWrite"
          unelevated
          no-caps
          color="primary"
          icon="upload_file"
          label="Excel 업로드"
          :loading="uploading"
          :disable="deleting || mappingBusy"
          @click="fileInput?.click()"
        />
      </div>
    </header>
    <input ref="fileInput" type="file" accept=".xlsx" class="hidden" @change="uploadFile" />
    <q-tabs
      v-model="view"
      dense
      align="left"
      no-caps
      active-color="primary"
      indicator-color="primary"
      class="resource-views"
      aria-label="자원 점검 보기"
    >
      <q-tab name="data" label="점검 결과" />
      <q-tab name="actions" label="조치 현황" />
      <q-tab name="compare" label="월별 비교" />
    </q-tabs>
    <div class="period-toolbar">
      <InspectionMonthPicker v-model="month" class="month-field" :disable="uploading || deleting" />
      <q-select
        v-if="data?.source"
        :model-value="data.source.id"
        :options="sourceOptions"
        emit-value
        map-options
        outlined
        dense
        label="점검 데이터"
        class="resource-source-select"
        :hint="`${data.source.uploadedBy || ''} · ${reportTime(data.source.uploadedAt)}`"
        :disable="busy"
        @update:model-value="selectSource"
      />
      <q-btn
        v-if="canWrite && data?.source"
        flat
        round
        dense
        icon="more_horiz"
        aria-label="점검 데이터 관리"
        :disable="busy"
        :loading="deleting"
      >
        <q-menu
          ><q-list
            ><q-item clickable v-close-popup @click="confirmDeleteSource"
              ><q-item-section avatar
                ><q-icon name="delete_outline" color="negative" /></q-item-section
              ><q-item-section class="text-negative">점검 데이터 삭제</q-item-section></q-item
            ></q-list
          ></q-menu
        >
      </q-btn>
      <q-btn
        flat
        round
        dense
        icon="refresh"
        aria-label="점검 결과 새로고침"
        :loading="refreshing"
        :disable="busy"
        @click="load(true)"
        ><q-tooltip>새로고침</q-tooltip></q-btn
      >
    </div>
    <q-banner
      v-if="error && !mappingOpen"
      rounded
      class="resource-error bg-red-1 text-negative"
      role="alert"
      >{{ error }}
      <template #action
        ><q-btn flat label="다시 불러오기" @click="load()" /><q-btn
          v-if="sourceId"
          flat
          label="최신 데이터 보기"
          @click="selectSource()"
      /></template>
    </q-banner>
    <div v-if="loading" class="resource-loading" role="status">
      <q-spinner color="primary" size="32px" /><span>점검 결과를 불러오고 있습니다.</span>
    </div>
    <template v-else-if="data">
      <section v-if="!data.source" class="resource-empty">
        <div class="empty-icon"><q-icon name="upload_file" size="28px" /></div>
        <div>
          <h2>선택한 월의 점검 데이터가 없습니다.</h2>
          <p>점검 Excel 파일을 업로드하면 서버별 사용량과 전월 대비 변화를 확인할 수 있습니다.</p>
        </div>
        <q-btn
          v-if="canWrite"
          outline
          no-caps
          color="primary"
          label="Excel 업로드"
          :loading="uploading"
          @click="fileInput?.click()"
        />
      </section>
      <ResourceMonthlyComparison
        v-if="data.source"
        v-show="view === 'compare'"
        :resource="data"
        :active="view === 'compare'"
      />
      <div v-show="view === 'data' || (actionsView && data.source)">
        <div v-if="!actionsView" class="target-coverage">
          <q-icon name="event_repeat" size="17px" />
          <template v-if="data.items.length"
            ><span
              >정기 점검 서버 <strong>{{ data.items.length }}대</strong></span
            ><span class="coverage-divider">·</span
            ><span
              >점검 결과 있음 <strong>{{ coveredTargets }}대</strong></span
            ></template
          >
          <span v-else>정기 점검 서버를 등록하면 점검 결과가 없는 서버도 확인할 수 있습니다.</span>
          <span v-if="data.source" class="comparison-note">{{
            data.comparison ? `전월 ${data.comparison.reportDate} 대비` : '전월 점검 데이터 없음'
          }}</span>
        </div>
        <template v-if="rows.length || data.source">
          <div v-if="!actionsView" class="resource-stats" aria-label="확인할 항목 선택">
            <button
              v-for="stat in stats"
              :key="stat.key"
              type="button"
              :class="['stat-card', stat.tone, { active: filter === stat.key }]"
              :aria-pressed="filter === stat.key"
              @click="selectFilter(stat.key)"
            >
              <div class="stat-label">
                <span>{{ stat.label }}</span
                ><q-icon :name="stat.icon" size="18px" />
              </div>
              <div class="stat-value">
                {{ stat.count }}<small>{{ stat.unit }}</small>
              </div>
              <p>{{ stat.hint }}</p>
            </button>
          </div>
          <section class="results-panel" :class="{ 'action-results': actionsView }">
            <div class="results-heading">
              <div>
                <h2>
                  {{ actionsView ? '서버별 조치 현황' : '서버별 점검 결과' }}
                  <span aria-live="polite">{{ filtered.length }}건</span>
                </h2>
                <p v-if="actionsView">
                  확인할 항목이나 조치 내역이 있는 서버입니다.
                  {{ canWrite ? '조치 상태를 눌러 변경하거나 내역을 확인하세요.' : '조치 상태를 누르면 내역이 열립니다.' }}
                </p>
              </div>
              <q-input
                v-model="search"
                outlined
                dense
                clearable
                placeholder="호스트명 / IP / 조치 내용 검색"
                aria-label="호스트명, IP, 조치 내용 검색"
                class="resource-search"
                ><template #prepend><q-icon name="search" size="19px" /></template
              ></q-input>
            </div>
            <div v-if="actionsView" class="action-filters" role="group" aria-label="조치 상태 필터">
              <button
                v-for="option in actionFilters"
                :key="option.key"
                type="button"
                :aria-pressed="actionFilter === option.key"
                @click="actionFilter = option.key"
              >
                {{ option.label }} <strong>{{ option.count }}</strong>
              </button>
            </div>
            <div v-else-if="filter !== 'all' || search" class="active-filters">
              <span v-if="filter !== 'all'">{{ activeFilterLabel }}</span
              ><span v-if="search">검색: {{ search }}</span
              ><q-btn
                flat
                dense
                no-caps
                color="primary"
                label="필터 초기화"
                @click="resetFilters"
              />
            </div>
            <div v-if="actionsView && !actionRows.length" class="no-actions" role="status">
              <q-icon name="check_circle_outline" size="26px" />
              선택한 점검 데이터에 조치 대상 서버가 없습니다.
            </div>
            <ResourceResultsTable
              v-else
              :key="`${data.month}:${data.source?.id}:${actionsView}`"
              :actions-view="actionsView"
              :rows="filtered"
              :can-view-asset="canViewAsset"
              :can-write="canWrite"
              :busy="busy"
              :saving-action-key="savingActionKey"
              @detail="openDetail"
              @actions="openDetail($event, 'actions')"
              @status="changeStatus"
              @mapping="openMapping"
              @reset="resetFilters"
            />
          </section>
          <p v-if="data.source && !actionsView" class="threshold-note">
            사용량 80% 이상은 주의, 90% 이상은 위험으로 표시합니다. 전월과 같은 항목을 측정한
            경우에만 증감을 표시합니다.
          </p>
        </template>
      </div>
    </template>
    <ResourceTargetsDialog v-if="targetsOpen" v-model="targetsOpen" @saved="targetsSaved" />
    <ResourceHostnameDialog
      v-if="hostnameOpen && data?.source"
      v-model="hostnameOpen"
      :source-id="data.source.id"
      @saved="load(true)"
    />
    <HealthResourceDetailDialog
      v-model="detailOpen"
      :record="detailRecord"
      :source-id="detailSourceId"
      :report-date="detailReportDate"
      :initial-tab="detailTab"
      @changed="load(true)"
    />
    <q-dialog
      :model-value="!!completion"
      aria-labelledby="completion-title"
      no-backdrop-dismiss
      :persistent="!!savingActionKey || completion?.reading"
      @update:model-value="completion = null"
    >
      <q-card v-if="completion" class="completion-dialog">
        <q-card-section class="mapping-heading">
          <div>
            <h2 id="completion-title">조치 완료</h2>
            <p>{{ completion.row.name }} · {{ completion.row.ip || 'IP 없음' }}</p>
          </div>
          <q-btn
            flat
            round
            dense
            icon="close"
            aria-label="조치 완료 창 닫기"
            :disable="!!savingActionKey || completion.reading"
            @click="completion = null"
          />
        </q-card-section>
        <q-card-section class="completion-body q-pt-none">
          <p v-if="completion.row.notes.length" class="completion-reason">
            <b>확인 사항</b>{{ completion.row.notes.join(' · ') }}
          </p>
          <ActionEvidenceInput
            v-model="completion.images"
            v-model:reading="completion.reading"
            :disabled="!!savingActionKey || completion.conflict"
          >
            <q-input
              v-model="completion.memo"
              type="textarea"
              outlined
              autofocus
              counter
              rows="4"
              maxlength="10000"
              label="조치 내용 (필수)"
              aria-required="true"
              stack-label
              placeholder="어떻게 조치했고 결과가 어땠는지 적어 주세요."
              :disable="!!savingActionKey"
            />
          </ActionEvidenceInput>
          <p v-if="completion.row.record?.action" class="text-caption q-mt-xs q-mb-none">
            기존 증빙은 유지되고 새로 첨부한 이미지가 추가됩니다.
          </p>
          <q-banner v-if="completion.error" rounded class="bg-red-1 text-negative q-mt-sm" role="alert">
            {{ completion.error }}
          </q-banner>
        </q-card-section>
        <q-card-actions align="right" class="q-px-md q-pt-none q-pb-md">
          <q-btn flat label="취소" :disable="!!savingActionKey || completion.reading" @click="completion = null" />
          <q-btn
            unelevated
            color="primary"
            label="조치 완료 저장"
            :loading="!!savingActionKey"
            :disable="busy || completion.reading || completion.conflict || !completion.memo.trim()"
            @click="saveStatus(completion.row, 'resolved')"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
    <q-dialog v-model="mappingOpen" :persistent="mappingBusy">
      <q-card class="resource-mapping-dialog">
        <q-card-section class="mapping-heading"
          ><div>
            <h2>자산 연결</h2>
            <p v-if="mappingRecord">
              {{ mappingRecord.hostName }} · {{ mappingRecord.ip || 'IP 없음' }}
            </p>
          </div>
          <q-btn
            flat
            round
            dense
            icon="close"
            aria-label="자산 연결 닫기"
            :disable="mappingBusy"
            v-close-popup
        /></q-card-section>
        <q-card-section class="q-pt-none"
          ><p v-if="canWrite" class="mapping-help">
            점검 대상을 자산 목록에서 찾아 선택해 주세요.<br />
            연결은 현재 사용 중에 유지되며, 보고서를 저장하면 해당 보고서에 반영됩니다.
          </p>
          <p v-else class="mapping-help">이 서버와 연결된 자산을 확인할 수 있습니다.</p>
          <p
            v-if="canWrite && mappingRecord?.mappingIssue === 'hostname_mismatch'"
            class="mapping-help"
          >
            자산의 호스트명이 바뀌었다면 자산 정보를 먼저 수정해 주세요.
          </p>
          <q-banner v-if="error" rounded class="bg-red-1 text-negative q-mb-md" role="alert">{{
            error
          }}</q-banner>
          <ResourceExceptionMapping
            v-if="mappingRecord"
            :record="mappingRecord"
            :disable="busy"
            @select="(asset) => applyMapping(mappingRecord!.key, asset)"
          />
        </q-card-section>
      </q-card>
    </q-dialog>
  </q-page>
</template>
<script setup lang="ts">
import { computed, ref, watch, onMounted, onBeforeUnmount } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useQuasar } from 'quasar';
import { api } from 'boot/axios';
import { useAuthStore } from 'src/stores/auth';
import { thisMonth, inspectionError, type InspectionAsset } from 'src/services/inspection';
import {
  changeResourceActionStatus,
  getResourceMonth,
  previewResourceMonth,
  changedMappings,
  rememberMappings,
  forgetMappings,
  type ResourceMonth,
} from 'src/services/inspectionResources';
import { reportTime, type ResourceServer } from 'src/services/inspectionReports';
import InspectionMonthPicker from 'src/components/inspection/InspectionMonthPicker.vue';
import ActionEvidenceInput from 'src/components/inspection/ActionEvidenceInput.vue';
import ResourceTargetsDialog from 'src/components/inspection/ResourceTargetsDialog.vue';
import ResourceHostnameDialog from 'src/components/inspection/ResourceHostnameDialog.vue';
import ResourceExceptionMapping from 'src/components/inspection/ResourceExceptionMapping.vue';
import ResourceResultsTable from 'src/components/inspection/ResourceResultsTable.vue';
import ResourceMonthlyComparison from 'src/components/inspection/ResourceMonthlyComparison.vue';
import {
  actionStates,
  resourceActionSummary,
  buildResourceResults,
  matchesResourceResult,
  type ResourceActionStatus,
  type ResourceResultRow,
  type ResourceFilter,
} from 'src/utils/inspectionResources';
import HealthResourceDetailDialog from './HealthResourceDetailDialog.vue';
const route = useRoute(),
  router = useRouter(),
  auth = useAuthStore(),
  $q = useQuasar();
const canWrite = computed(() => auth.me?.isInternal !== false);
const canViewAsset = computed(
  () => !!(auth.me?.isAdmin || auth.me?.permissions?.includes('asset')),
);
const month = computed({
  get: () =>
    typeof route.query.month === 'string' && /^20\d{2}-(0[1-9]|1[0-2])$/.test(route.query.month)
      ? route.query.month
      : thisMonth(),
  set: (value: string) => {
    void router.replace({ query: { ...route.query, month: value, source: undefined } });
  },
});
const view = computed({
  get: () => {
    const tab = route.query.tab;
    return tab === 'compare' || tab === 'actions' ? tab : 'data';
  },
  set: (value: string) => {
    void router.replace({
      query: { ...route.query, tab: value === 'data' ? undefined : value },
    });
  },
});
const actionsView = computed(() => view.value === 'actions');
const sourceId = computed(() =>
  typeof route.query.source === 'string' ? route.query.source : undefined,
);
const sourceOptions = computed(() =>
  (data.value?.sources || []).map((source, index) => ({
    value: source.id,
    label: `${source.reportDate} · ${source.title}${index === 0 ? ' (최신)' : ''}`,
  })),
);
const uploading = ref(false),
  deleting = ref(false);
const fileInput = ref<HTMLInputElement | null>(null);
let disposed = false;
const data = ref<ResourceMonth | null>(null),
  loading = ref(false),
  error = ref('');
const searches = ref({ data: '', actions: '' });
const search = computed({
  get: () => searches.value[actionsView.value ? 'actions' : 'data'],
  set: (value: string | null) => {
    searches.value[actionsView.value ? 'actions' : 'data'] = value ?? '';
  },
});
const mappingBusy = ref(false);
const refreshing = ref(false);
const savingActionKey = ref('');
const completion = ref<{
  row: ResourceResultRow;
  memo: string;
  images: string[];
  reading: boolean;
  error: string;
  conflict: boolean;
} | null>(null);
const busy = computed(
  () => refreshing.value || uploading.value || deleting.value || mappingBusy.value || !!savingActionKey.value,
);
const filter = ref<ResourceFilter>('all');
type ActionFilter = 'all' | ResourceActionStatus;
const actionFilter = ref<ActionFilter>('all');
const targetsOpen = ref(false),
  hostnameOpen = ref(false),
  detailOpen = ref(false),
  mappingOpen = ref(false);
const detailRecord = ref<ResourceServer | null>(null),
  detailSourceId = ref(''),
  detailReportDate = ref('');
const detailTab = ref<'resources' | 'actions'>('resources');
const mappingKey = ref('');
const mappingRecord = computed(() =>
  data.value?.records.find((record) => record.key === mappingKey.value),
);
const rows = computed(() => (data.value ? buildResourceResults(data.value) : []));
const actionRows = computed(() => rows.value.filter((row) => row.actionStatus));
const actionFilters = computed(() => resourceActionSummary(actionRows.value));
const filtered = computed(() => {
  if (!actionsView.value)
    return rows.value.filter((row) => matchesResourceResult(row, filter.value, search.value));
  return actionRows.value.filter(
    (row) =>
      (actionFilter.value === 'all' || row.actionStatus === actionFilter.value) &&
      matchesResourceResult(row, 'all', search.value),
  );
});
const coveredTargets = computed(
  () => data.value?.items.filter((item) => item.records.length).length || 0,
);
const stats = computed(() => [
  {
    key: 'measured' as const,
    label: '전체 측정 결과',
    count: rows.value.filter((row) => row.record).length,
    unit: '건',
    hint: '업로드한 데이터 기준',
    icon: 'dns',
    tone: 'measured',
  },
  {
    key: 'attention' as const,
    label: '확인 필요',
    count: rows.value.filter((row) => row.attention).length,
    unit: '건',
    hint: '사용량 · 오류 · 조치 항목',
    icon: 'error_outline',
    tone: 'attention',
  },
  {
    key: 'missing' as const,
    label: '결과 없는 서버',
    count: rows.value.filter((row) => !row.record).length,
    unit: '대',
    hint: '정기 점검 대상 중',
    icon: 'playlist_add_check',
    tone: 'missing',
  },
  {
    key: 'unlinked' as const,
    label: '자산 미연결',
    count: rows.value.filter((row) => row.record && !row.asset).length,
    unit: '건',
    hint: '등록 자산과 연결되지 않은 서버',
    icon: 'link_off',
    tone: 'unlinked',
  },
]);
const activeFilterLabel = computed(
  () => stats.value.find((stat) => stat.key === filter.value)?.label,
);
function resetFilters() {
  if (actionsView.value) actionFilter.value = 'all';
  else filter.value = 'all';
  search.value = '';
}
function selectFilter(value: ResourceFilter) {
  filter.value = filter.value === value ? 'all' : value;
  search.value = '';
}
function openMapping(record: ResourceServer) {
  if (busy.value) return;
  mappingKey.value = record.key;
  error.value = '';
  mappingOpen.value = true;
}
let generation = 0;
async function load(background = false) {
  const request = ++generation;
  mappingBusy.value = false;
  refreshing.value = true;
  if (!background) {
    filter.value = 'all';
    actionFilter.value = 'all';
    searches.value = { data: '', actions: '' };
    loading.value = true;
    data.value = null;
  }
  error.value = '';
  try {
    const result = await getResourceMonth(month.value, sourceId.value);
    if (request === generation) {
      data.value = result;
      if (result.source) rememberMappings(result.month, result.source.id, result.records);
      const linked = result.records.find((record) => record.key === mappingKey.value);
      if (mappingOpen.value && linked?.asset && linked.mappingState === 'automatic')
        mappingOpen.value = false;
    }
  } catch (e) {
    if (request === generation) error.value = inspectionError(e);
  } finally {
    if (request === generation) {
      loading.value = false;
      refreshing.value = false;
    }
  }
}
function selectSource(id?: string) {
  void router.replace({ query: { ...route.query, source: id || undefined } });
}
async function uploadFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file || uploading.value || !canWrite.value) return;
  if (!file.name.endsWith('.xlsx')) {
    $q.notify({ type: 'negative', message: '.xlsx 파일을 선택해 주세요.' });
    return;
  }
  uploading.value = true;
  const startingMonth = month.value;
  try {
    const form = new FormData();
    form.append('file', file);
    const { data: uploaded } = await api.post<{ id: string; reportDate: string }>(
      '/health-reports',
      form,
    );
    if (disposed) return;
    const uploadedMonth = uploaded.reportDate.slice(0, 7);
    forgetMappings(uploadedMonth, uploaded.id);
    $q.notify({ type: 'positive', message: `${uploaded.reportDate} 점검 자료를 업로드했습니다.` });
    if (month.value === startingMonth) {
      const sameSelection = month.value === uploadedMonth && sourceId.value === uploaded.id;
      await router.replace({
        query: { ...route.query, month: uploadedMonth, source: uploaded.id, tab: 'data' },
      });
      if (sameSelection) await load();
    }
  } catch (e) {
    if (!disposed) $q.notify({ type: 'negative', message: inspectionError(e) });
  } finally {
    uploading.value = false;
  }
}
function confirmDeleteSource() {
  const source = data.value?.source;
  if (!source || !canWrite.value) return;
  const selectedMonth = month.value;
  $q.dialog({
    title: '점검 데이터 삭제',
    message: `${source.reportDate} · ${source.title} 데이터를 삭제하시겠습니까?`,
    cancel: { label: '취소', flat: true },
    ok: { label: '삭제', color: 'negative', unelevated: true },
  }).onOk(() => {
    void (async () => {
      deleting.value = true;
      try {
        await api.delete(`/health-reports/${source.id}`);
        forgetMappings(selectedMonth, source.id);
        if (disposed) return;
        $q.notify({ type: 'positive', message: '점검 데이터를 삭제했습니다.' });
        if (month.value === selectedMonth) {
          if (sourceId.value === source.id) {
            await router.replace({ query: { ...route.query, source: undefined } });
          } else {
            await load();
          }
        }
      } catch (e) {
        if (!disposed) $q.notify({ type: 'negative', message: inspectionError(e) });
      } finally {
        deleting.value = false;
      }
    })();
  });
}
async function applyMapping(rowKey: string, asset: InspectionAsset | null) {
  if (!data.value?.source || uploading.value || deleting.value) return;
  const current = data.value;
  const sourceId = current.source!.id;
  const request = ++generation;
  mappingBusy.value = true;
  error.value = '';
  try {
    const result = await previewResourceMonth(
      current.month,
      sourceId,
      changedMappings(current.records, rowKey, asset),
    );
    if (request !== generation) return;
    data.value = result;
    rememberMappings(current.month, sourceId, result.records);
    mappingOpen.value = false;
  } catch (e) {
    if (request === generation) error.value = inspectionError(e);
  } finally {
    if (request === generation) mappingBusy.value = false;
  }
}
function targetsSaved() {
  $q.notify({ type: 'positive', message: '정기 점검 서버를 저장했습니다.' });
  void load(true);
}
function changeStatus(row: ResourceResultRow, status: ResourceActionStatus) {
  if (!row.record || !row.actionStatus || row.actionStatus === status || busy.value || !canWrite.value)
    return;
  if (status === 'resolved') {
    completion.value = {
      row, memo: row.record.action?.memo ?? '', images: [], reading: false, error: '', conflict: false,
    };
    return;
  }
  void saveStatus(row, status);
}
async function saveStatus(row: ResourceResultRow, status: ResourceActionStatus) {
  const source = data.value?.source;
  if (!source || !row.record || !row.actionStatus || busy.value || !canWrite.value)
    return;
  const dialog = completion.value;
  const memo = dialog?.memo.trim() ?? '';
  if (status === 'resolved' && (!dialog || dialog.reading || dialog.conflict || !memo)) return;
  if (dialog) dialog.error = '';
  savingActionKey.value = row.key;
  try {
    await changeResourceActionStatus(
      month.value,
      source.id,
      row.record.key,
      row.actionStatus,
      status === 'resolved'
        ? { status, memo, previous_memo: row.record.action?.memo ?? '', additional_images: dialog?.images ?? [] }
        : { status },
    );
    completion.value = null;
    $q.notify({ type: 'positive', message: `${row.name} 조치 상태를 변경했습니다. (${actionStates[status].label})` });
    if (data.value?.source?.id === source.id) await load(true);
  } catch (e) {
    const conflict = (e as { response?: { status?: number } }).response?.status === 409;
    if (dialog) {
      dialog.error = inspectionError(e);
      dialog.conflict = conflict;
    } else {
      $q.notify({ type: 'negative', message: inspectionError(e) });
    }
    if (conflict && data.value?.source?.id === source.id) await load(true);
  } finally {
    savingActionKey.value = '';
  }
}
function openDetail(record: ResourceServer, tab: 'resources' | 'actions' = 'resources') {
  detailTab.value = tab;
  detailRecord.value = record;
  detailSourceId.value = data.value?.source?.id || '';
  detailReportDate.value = data.value?.source?.reportDate || '';
  detailOpen.value = true;
}
watch(
  [month, sourceId],
  () => {
    completion.value = null;
    mappingOpen.value = false;
    detailOpen.value = false;
    void load();
  },
  { immediate: true },
);
function refreshAfterAssetEdit() {
  if (
    document.visibilityState === 'visible' &&
    !loading.value &&
    !busy.value &&
    !completion.value &&
    !targetsOpen.value &&
    !detailOpen.value
  )
    void load(true);
}
onMounted(() => {
  window.addEventListener('focus', refreshAfterAssetEdit);
});
onBeforeUnmount(() => {
  disposed = true;
  window.removeEventListener('focus', refreshAfterAssetEdit);
  generation++;
});
</script>
<style scoped>
.resource-page {
  max-width: 1480px;
  margin: auto;
  padding: 26px 32px;
  color: #26344a;
}
.resource-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 20px;
  margin-bottom: 22px;
  flex-wrap: wrap;
}
h1 {
  font-size: 28px;
  line-height: 1.3;
  font-weight: 750;
  letter-spacing: -0.7px;
  margin: 0 0 8px;
}
h2 {
  font-size: 16px;
  line-height: 1.5;
  font-weight: 650;
  margin: 0;
}
p {
  color: #748195;
  font-size: 13px;
  line-height: 1.6;
  margin: 0;
}
.resource-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}
.resource-actions :deep(.q-btn) {
  min-height: 38px;
  border-radius: 7px;
}
.resource-views {
  margin-bottom: 18px;
  border-bottom: 1px solid #e5ebf2;
}
.period-toolbar {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid #e5ebf2;
}
.period-toolbar > .q-btn {
  margin-top: 4px;
}
.month-field {
  width: 182px;
}
.resource-error {
  margin-bottom: 20px;
}
.resource-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-height: 300px;
  color: #8190a3;
}
.resource-source-select {
  flex: 1;
  min-width: 0;
}
.target-coverage {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  font-size: 12px;
  color: #7b8798;
  margin: 12px 2px 18px;
}
.target-coverage strong {
  font-weight: 600;
  color: #53657d;
}
.comparison-note {
  margin-left: auto;
  font-size: 11px;
}
.coverage-divider {
  color: #c4cedb;
}
.resource-empty {
  display: flex;
  align-items: center;
  gap: 18px;
  border: 1px dashed #cad8e7;
  border-radius: 12px;
  background: #f8fbff;
  padding: 26px;
}
.resource-empty h2 {
  margin-bottom: 6px;
}
.resource-empty .q-btn {
  margin-left: auto;
  white-space: nowrap;
}
.empty-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 52px;
  height: 52px;
  flex-shrink: 0;
  border-radius: 12px;
  color: var(--q-primary);
  background: #eaf2fd;
}
.resource-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 22px;
}
.stat-card {
  font: inherit;
  text-align: left;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 11px;
  padding: 14px 17px;
  cursor: pointer;
  color: #516178;
  transition:
    border-color 0.15s,
    background 0.15s;
}
.stat-card:hover {
  border-color: #b0c5df;
  background: #fafcff;
}
.stat-card.active {
  border-color: var(--q-primary);
  background: #f2f7ff;
  box-shadow: inset 0 0 0 1px var(--q-primary);
}
.stat-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
}
.stat-label .q-icon {
  color: #a6b4c6;
}
.stat-value {
  font-size: 27px;
  line-height: 1.25;
  font-weight: 700;
  color: #24364d;
  margin-top: 8px;
}
.stat-value small {
  font-size: 12px;
  font-weight: 400;
  margin-left: 5px;
  color: #8a97a8;
}
.stat-card p {
  font-size: 11px;
  margin-top: 5px;
}
.stat-card.attention .stat-value {
  color: #b35b37;
}
.stat-card.unlinked .stat-value {
  color: #977239;
}
.results-panel {
  background: white;
  border: 1px solid #e1e8f0;
  border-radius: 14px;
  overflow: hidden;
}
.results-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  padding: 18px 20px;
}
.results-heading h2 span {
  color: #8591a1;
  font-size: 13px;
  font-weight: 400;
  margin-left: 6px;
}
.results-heading p {
  font-size: 12px;
  margin-top: 4px;
}
.resource-search {
  width: 300px;
}
.action-results {
  margin-top: 18px;
}
.action-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 0 20px 16px;
}
.action-filters button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: 1px solid #dce3ed;
  border-radius: 7px;
  background: transparent;
  color: #516178;
  font: inherit;
  font-size: 13px;
  padding: 7px 13px;
  cursor: pointer;
}
.action-filters button:hover,
.action-filters button[aria-pressed='true'] {
  background: #eef4ff;
  border-color: #9bbbf5;
  color: #1d4da8;
}
.action-filters button[aria-pressed='true'] {
  font-weight: 650;
}
.action-filters strong {
  font-variant-numeric: tabular-nums;
}
.no-actions {
  border-top: 1px solid #e5ebf2;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 44px 18px;
  gap: 10px;
  text-align: center;
  color: #5f6b7c;
}
:global(body.body--dark .resource-page .action-filters button),
:global(body.body--dark .resource-page .no-actions) {
  color: #cbd5e1;
  border-color: #475569;
}
:global(body.body--dark .resource-page .action-filters button[aria-pressed='true']),
:global(body.body--dark .resource-page .action-filters button:hover) {
  background: #203859;
  border-color: #6794d9;
  color: #c2dcff;
}
.active-filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 0 22px 14px;
  font-size: 12px;
}
.active-filters > span {
  background: #eef4fd;
  color: #4973a6;
  padding: 4px 9px;
  border-radius: 5px;
}
.threshold-note {
  margin-top: 8px;
  padding-left: 2px;
  font-size: 11px;
  color: #8c97a7;
}
.completion-dialog,
.resource-mapping-dialog {
  width: 540px;
  max-width: calc(100vw - 32px);
  border-radius: 12px;
}
.completion-dialog {
  display: flex;
  flex-direction: column;
  max-height: calc(100dvh - 48px);
}
.completion-body {
  min-height: 0;
  overflow-y: auto;
}
.completion-reason {
  margin-bottom: 16px;
  padding: 12px;
  border-radius: 8px;
  background: var(--bo-canvas);
  color: var(--bo-secondary);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.completion-reason b {
  display: block;
  color: var(--bo-muted);
  font-size: 11px;
  margin-bottom: 4px;
}
.mapping-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.mapping-heading p {
  margin-top: 4px;
  overflow-wrap: anywhere;
}
.mapping-help {
  margin-bottom: 16px;
}
@media (max-width: 1100px) {
  .resource-page {
    padding: 24px;
  }
  .stat-card {
    padding: 16px;
  }
}
@media (max-width: 599px) {
  .resource-page {
    padding: 20px 16px;
  }
  .resource-header {
    gap: 18px;
    margin-bottom: 24px;
  }
  h1 {
    font-size: 26px;
  }
  .resource-actions {
    width: 100%;
    justify-content: space-between;
    flex-wrap: wrap;
  }
  .period-toolbar {
    gap: 10px;
    flex-wrap: wrap;
    padding-bottom: 8px;
  }
  .month-field {
    width: calc(100% - 88px);
  }
  .resource-source-select {
    order: 4;
    flex-basis: 100%;
  }
  .resource-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
    margin-bottom: 20px;
  }
  .stat-card {
    padding: 12px 14px;
  }
  .stat-label {
    font-size: 12px;
  }
  .stat-value {
    margin-top: 6px;
    font-size: 25px;
  }
  .stat-card p {
    display: none;
  }
  .results-heading {
    padding: 18px;
    gap: 14px;
  }
  .resource-search {
    width: 100%;
  }
  .action-filters {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    padding: 0 18px 16px;
  }
  .active-filters {
    padding: 0 18px 12px;
  }
  .resource-empty {
    padding: 20px;
    flex-wrap: wrap;
  }
  .resource-empty > div:nth-child(2) {
    flex: 1;
    min-width: 180px;
  }
  .resource-empty .q-btn {
    margin-left: 0;
  }
  .resource-empty h2 {
    font-size: 15px;
  }
  .target-coverage {
    font-size: 11px;
    margin-bottom: 16px;
  }
  .comparison-note {
    margin-left: 0;
  }
}
</style>
