<template>
  <q-page class="bo-page deployments" padding>
    <header class="release-heading">
      <h1 class="bo-page-title q-ma-none">배포 관리</h1>
      <div class="month-nav">
        <q-btn flat dense round icon="chevron_left" aria-label="이전 달" @click="changeMonth(-1)" />
        <button class="month-label" type="button" aria-label="배포 월 선택">
          {{ month.slice(0, 4) }}년 {{ Number(month.slice(5)) }}월
          <q-icon name="expand_more" size="18px" />
          <q-menu
            v-model="calendar"
            anchor="bottom middle"
            self="top middle"
            :offset="[0, 8]"
            @before-show="year = Number(month.slice(0, 4))"
          >
            <div class="release-month-picker">
              <div class="row items-center justify-between q-mb-sm">
                <q-btn flat round dense icon="chevron_left" aria-label="이전 연도" @click="year--" />
                <b>{{ year }}년</b>
                <q-btn flat round dense icon="chevron_right" aria-label="다음 연도" @click="year++" />
              </div>
              <div class="month-options">
                <q-btn
                  v-for="m in 12"
                  :key="m"
                  flat
                  :class="{ 'bg-primary text-white': month === monthKey(m) }"
                  :label="m + '월'"
                  v-close-popup
                  @click="setMonth(monthKey(m))"
                />
              </div>
            </div>
          </q-menu>
        </button>
        <q-btn flat dense round icon="chevron_right" aria-label="다음 달" @click="changeMonth(1)" />
        <q-btn
          v-if="month !== nowKst().slice(0, 7)"
          flat
          dense
          label="이번 달"
          class="muted"
          @click="setMonth(nowKst().slice(0, 7))"
        />
      </div>
      <div class="heading-actions">
        <span v-if="!internal" class="muted">조회 전용</span>
        <q-btn
          flat
          round
          dense
          icon="refresh"
          aria-label="새로고침"
          :loading="loading"
          :disable="busy"
          @click="reload()"
          ><q-tooltip>새로고침</q-tooltip></q-btn
        >
        <q-btn
          v-if="manager && monthly.length === 1"
          outline
          label="누락 회차 만들기"
          :loading="busy"
          @click="create"
        />
      </div>
    </header>
    <q-banner v-if="error" rounded class="bg-orange-1 text-brown-10 q-mb-md" role="alert">
      {{ error }}<template #action><q-btn flat label="다시 불러오기" @click="reload()" /></template>
    </q-banner>
    <div v-if="monthly.length" class="release-calendar" role="group" aria-label="정기 배포 회차">
      <div v-for="r in monthly" :key="r.id" class="round-option" :class="{ selected: r.id === selected }">
        <button
          type="button"
          class="select-round"
          :aria-pressed="r.id === selected"
          :aria-label="roundName(r.id) + ' 정기 배포, ' + stages[r.phase] + ', ' + r.deploymentDate + ', 계획 ' + timeSpan(r.start, r.end) + (r.actualStart ? ', 실제 ' + timeSpan(r.actualStart, r.actualEnd) : '') + ', SR ' + r.count + '건'"
          @click="r.id !== selected && open(r.id)"
        >
          <q-tooltip :delay="650">
            {{ roundName(r.id) }} · 계획서 {{ documentLabel(r, 'PLAN') }} · 결과서 {{ documentLabel(r, 'RESULT') }}
          </q-tooltip>
        </button>
        <span class="release-day" aria-hidden="true">
          <strong>{{ Number(r.deploymentDate.slice(8)) }}</strong>
          <span>목요일</span>
        </span>
        <span class="round-info">
          <span class="round-top"
            ><b>{{ r.number }}차 정기 배포</b><span class="round-count">SR {{ r.count }}건</span></span
          >
          <span class="round-meta">
            <component
              :is="editableRound === r.id ? 'button' : 'span'"
              class="round-date"
              :type="editableRound === r.id ? 'button' : undefined"
              :aria-label="editableRound === r.id ? '일정 설정' : undefined"
              @click="editableRound === r.id && editSchedule()"
            >
              <span class="date-prefix">{{ shortDate(r.deploymentDate) }} (목)</span>
              <span class="time-pair">
                <span v-if="r.start">계획 {{ timeSpan(r.start, r.end) }}</span>
                <span v-else>{{ editableRound === r.id ? '계획 시간 설정' : '시간 미정' }}</span>
                <span v-if="r.actualStart">실제 {{ timeSpan(r.actualStart, r.actualEnd) }}</span>
              </span>
              <template v-if="editableRound === r.id">
                <q-icon class="edit-date" name="edit" size="13px" />
                <q-tooltip>일정 설정</q-tooltip>
              </template>
            </component>
          </span>
        </span>
        <div class="round-status">
          <span class="stage" :class="r.phase">{{ stages[r.phase] }}</span>
          <q-btn
            v-if="manager && before && editableRound === r.id"
            dense flat round icon="more_horiz" aria-label="회차 관리" class="round-more"
            :disable="busy"
          >
            <q-menu auto-close anchor="bottom right" self="top right" :offset="[0, 6]">
              <q-list class="release-menu round-menu">
                <q-item clickable @click="editSchedule">
                  <q-item-section avatar><q-icon name="edit_calendar" /></q-item-section>
                  <q-item-section>일정 설정</q-item-section>
                </q-item>
                <q-separator inset />
                <q-item clickable class="text-negative" @click="cancel">
                  <q-item-section avatar><q-icon name="event_busy" /></q-item-section>
                  <q-item-section>회차 취소</q-item-section>
                </q-item>
              </q-list>
            </q-menu>
          </q-btn>
        </div>
      </div>
    </div>
    <div v-else-if="!loading && !error" class="release-panel empty month-empty">
      <q-icon name="event_available" size="34px" />
      <h2>등록된 배포 일정이 없습니다</h2>
      <p>
        {{
          manager
            ? '첫째 목요일과 셋째 목요일에 정기 배포 회차를 만듭니다.'
            : '다른 달을 선택하거나 관리자에게 등록을 요청하세요.'
        }}
      </p>
      <q-btn
        v-if="manager"
        unelevated
        color="primary"
        icon="add"
        label="정기 회차 만들기"
        :loading="busy"
        @click="create"
      />
    </div>
    <section
      v-if="round && round.id === selected"
      class="release-panel"
      :aria-label="roundName(round.id) + ' 배포 상세'"
    >
      <div class="release-nav">
        <q-tabs
          :model-value="tab"
          @update:model-value="selectTab"
          dense
          align="left"
          active-color="primary"
          narrow-indicator
          class="release-tabs"
          outside-arrows
          mobile-arrows
          no-caps
        >
          <q-tab v-for="(name, key) in tabs" :key="key" :name="key" :aria-label="name">
            <span class="tab-copy"
              >{{ name }}
              <span v-if="key === 'items'" class="tab-count">{{ round.count }}</span>
              <template v-else-if="key === 'PLAN' || key === 'RESULT'">
                <q-icon v-if="reportState(key)?.final" name="check_circle" size="15px" class="confirmed" />
                <span v-else-if="reportState(key)" class="draft-mark">초안</span>
                <q-tooltip>{{ documentLabel(round, key) }}</q-tooltip>
              </template>
            </span>
          </q-tab>
        </q-tabs>
      </div>
      <q-banner v-if="warning" rounded class="bg-orange-1 text-brown-10 q-ma-md" role="alert">{{
        warning
      }}</q-banner>
      <q-banner v-if="round.completionPending" rounded class="bg-orange-1 text-brown-10 q-ma-md" role="status">
        결과서를 확정했습니다. SR {{ round.completionPending }}건은 자동 처리 중입니다.
        잠시 후 새로고침해 주세요.
      </q-banner>
      <DeploymentItems
        v-if="tab === 'items'"
        :key="round.id"
        :round="round"
        :rounds="rounds"
        :save="save"
        :busy="busy || loading"
        :write="internal"
        :initial="initial"
        @reload="reload()"
        @status-busy="busy = $event"
        @status-changed="statusChanged"
        @open="open"
        @resume="resume"
        @picked="clearInitial"
      />
      <DeploymentReports
        ref="reportPanel"
        v-else-if="tab === 'PLAN' || tab === 'RESULT'"
        :key="round.id + tab"
        :kind="tab"
        :round="round"
        :save="save"
        :manager="manager"
        :write="internal"
        :busy="busy"
        :edition="Number(route.query.edition)"
        @items="tab = 'items'"
        @schedule="editSchedule"
      />
      <DeploymentHistory v-else :key="round.id" :history="round.history" />
    </section>
    <q-dialog v-model="modalOpen" :persistent="busy" aria-labelledby="round-dialog-title">
      <q-card class="deployment-dialog round-dialog" :class="{ 'compact-round': modal !== 'edit' }">
        <q-card-section class="round-dialog-heading">
          <div>
            <div class="round-context">{{ roundName(selected) }} 정기 배포</div>
            <h2 id="round-dialog-title">{{ dialogTitle }}</h2>
          </div>
          <q-btn flat dense round icon="close" aria-label="닫기" :disable="busy" v-close-popup />
        </q-card-section>
        <q-card-section class="round-dialog-body">
          <template v-if="modal === 'edit'">
            <div v-if="round" class="deployment-day">
              <q-icon name="event" size="18px" />
              <strong>{{ shortDate(round.deploymentDate) }} (목)</strong>
              <span>{{ round.number === 1 ? '첫째' : '셋째' }} 목요일</span>
            </div>
            <div v-if="!before && round" class="signed-time">
              <span>확정된 계획 시간</span>
              <strong>{{ timeSpan(round.start, round.end) }}</strong>
            </div>
            <p v-if="originalPlanDay" class="original-day">
              기존 계획서는 {{ originalPlanDay }}에 배포하는 일정으로 확정됐습니다.
              결과서에는 정기 배포일을 적용합니다.
            </p>
            <div v-for="field in timeFields" :key="field.key" class="time-section">
              <div class="time-header">
                <strong>{{ field.label }} 시간</strong>
                <template v-if="field.key === 'actual'">
                  <span v-if="usePlan">계획 시간 사용 중</span>
                  <q-btn v-else dense flat color="primary" label="계획 시간 사용" @click="usePlan = true" />
                </template>
                <q-btn v-else-if="schedule.plan.start || schedule.plan.end" dense flat label="시간 비우기"
                  @click="schedule.plan = timeInput('', '')" />
              </div>
              <div class="schedule-inputs">
                <q-input
                  v-for="key in timeKeys" :key="key"
                  :model-value="field.value[key]" outlined dense type="time" stack-label
                  :label="key === 'start' ? '시작' : '종료'"
                  :aria-label="field.label + (key === 'start' ? ' 시작' : ' 종료')"
                  @update:model-value="updateTime(field.key, key, String($event || ''))"
                />
              </div>
            </div>
            <div class="schedule-options">
              <span v-if="scheduleError" role="alert" class="text-negative">{{ scheduleError }}</span>
              <span v-else-if="planChanged && reportState('PLAN')?.final">계획 시간을 바꾸면 계획서를 개정하고 다시 확정해야 합니다.</span>
              <span v-else-if="!before">실제 시간은 결과서에만 반영됩니다.</span>
              <span v-else>한국 시간 기준</span>
            </div>
            <div v-if="before" class="schedule-lead">
              <span>총괄 담당자</span>
              <strong>{{ round?.planLead }}</strong>
            </div>
            <details v-if="manager && before" class="delegation" :open="!!round?.leadId">
              <summary><q-icon name="chevron_right" size="17px" />회차 관리 권한 위임</summary>
              <q-select v-model="schedule.lead_id" outlined dense clearable label="위임할 담당자"
                :options="leads" option-value="id" option-label="name" emit-value map-options
                :loading="loadingLeads" @clear="schedule.lead_id = ''" />
            </details>
          </template>
          <template v-else-if="modal === 'cancel'">
            <p>이 회차의 SR 편성을 해제합니다. 취소 사유는 변경 이력에 남습니다.</p>
            <q-input v-model="cancelReason" outlined autofocus type="textarea" rows="3"
              maxlength="5000" aria-label="취소 사유" placeholder="취소 사유를 입력해 주세요" />
          </template>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="modal === 'cancel' ? '돌아가기' : '취소'" :disable="busy" v-close-popup />
          <q-btn :color="modal === 'cancel' ? 'negative' : 'primary'" unelevated
            :label="modal === 'cancel' ? '회차 취소' : '저장'" :loading="busy"
            :disable="modal === 'cancel' ? !cancelReason.trim() : !!scheduleError"
            @click="saveSettings" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useQuasar } from 'quasar';
import { api } from 'src/boot/axios';
import type { SRStatus } from 'src/services/sr';
import { useAuthStore } from 'src/stores/auth';
import {
  deploymentPath,
  srDeploymentApi as url,
  documentLabel,
  listRounds,
  timeSpan,
  nowKst,
  roundName,
  stages,
  deploymentError,
  type Detail,
  type Round,
  type Target,
  type Save,
} from 'src/services/srDeployments';
import DeploymentHistory from './components/DeploymentHistory.vue';
import DeploymentItems from './components/DeploymentItems.vue';
import DeploymentReports from './components/DeploymentReports.vue';

const route = useRoute(),
  router = useRouter(),
  auth = useAuthStore(),
  q = useQuasar();
const internal = computed(() => auth.me?.isInternal !== false);
const manager = computed(
  () => internal.value && !!(auth.me?.isAdmin || auth.me?.permissions?.includes('sr_manager')),
);
const rounds = ref<Round[]>([]),
  round = ref<Detail | null>(null);
const selected = ref(''),
  month = ref(nowKst().slice(0, 7));
const tabs = {
  items: '배포 대상',
  PLAN: '배포계획서',
  RESULT: '배포결과서',
  history: '변경 이력',
};
const tab = ref<keyof typeof tabs>('items');
const reportPanel = ref<InstanceType<typeof DeploymentReports>>();
async function selectTab(value: keyof typeof tabs) {
  if (tab.value === 'items' && busy.value) return;
  if (value !== tab.value && (!reportPanel.value || (await reportPanel.value.canLeave()))) tab.value = value;
}
const initial = ref<string[]>([]);
const monthly = computed(() =>
  rounds.value.filter((d) => d.month === month.value).sort((a, b) => a.number - b.number),
);
const control = computed(() => internal.value && round.value?.canControl);
const before = computed(() => ['DRAFT', 'PLANNED'].includes(round.value?.phase || ''));
const canSetActual = computed(() =>
  ['PLANNED', 'REVIEW'].includes(round.value?.phase || '') ||
  (manager.value && round.value?.phase === 'CLOSED' && reportState('RESULT')?.final === false),
);
const editableRound = computed(() =>
  control.value && (before.value || canSetActual.value) && round.value?.id === selected.value ? selected.value : '',
);
const originalPlanDay = computed(() => {
  if (before.value || !round.value) return '';
  const day = reportState('PLAN')?.snapshot.start.slice(0, 10);
  return day && day !== round.value.deploymentDate ? day : '';
});
const error = ref(''),
  warning = ref(''),
  loading = ref(false),
  busy = ref(false);
const modal = ref<'' | 'edit' | 'cancel'>('');
const modalOpen = computed({
  get: () => !!modal.value,
  set: (show) => {
    if (!show) modal.value = '';
  },
});
const leads = ref<{ id: string; name: string }[]>([]);
const year = ref(0),
  calendar = ref(false);
const monthKey = (n: number) => String(year.value) + '-' + String(n).padStart(2, '0');
const shortDate = (iso: string) => Number(iso.slice(5, 7)) + '월 ' + Number(iso.slice(8, 10)) + '일';
function reportState(kind: 'PLAN' | 'RESULT') {
  return round.value?.reports.filter((r) => r.kind === kind).at(-1);
}
let serial = 0;
async function reload(wanted = selected.value) {
  const ticket = ++serial;
  loading.value = true;
  error.value = '';
  try {
    const data = await listRounds();
    if (ticket !== serial) return;
    rounds.value = data;
    const list = monthly.value;
    if (wanted && !list.some((r) => r.id === wanted)) {
      selected.value = '';
      round.value = null;
      error.value = '선택한 회차를 찾을 수 없습니다. 회차 목록에서 다시 선택해 주세요.';
      return;
    }
    const pick =
      list.find((r) => r.id === wanted) ||
      list.find((r) => r.phase === 'REVIEW') ||
      list.find((r) => ['DRAFT', 'PLANNED'].includes(r.phase)) ||
      list.at(-1);
    selected.value = pick?.id || '';
    const detail = pick ? (await api.get<Detail>(url + '/' + pick.id)).data : null;
    if (ticket === serial) round.value = detail;
  } catch (e) {
    if (ticket === serial) error.value = deploymentError(e);
  } finally {
    if (ticket === serial) loading.value = false;
  }
}
function clearInitial() {
  initial.value = [];
  void router.replace({ query: { ...route.query, srs: undefined } });
}
function statusChanged(id: string, status: SRStatus) {
  const row = round.value?.items.find((r) => r.srId === id);
  if (row) row.status = status;
  // 상태에 따라 실행 제외 여부와 결과서 자동 완료 대상도 달라진다.
  void reload();
}
async function resume(item: Target) {
  if (busy.value || !item.fromRound || !round.value) return;
  busy.value = true;
  try {
    const source = rounds.value.find((r) => r.id === item.fromRound);
    await api.post(url + '/' + item.fromRound + '/items/' + item.srId + '/move', {
      version: source?.version,
      target: round.value.id,
      reason: '이동 재시도',
    });
    await reload();
  } catch (e) {
    q.notify({ type: 'negative', message: deploymentError(e) });
  } finally {
    busy.value = false;
  }
}
function open(id: string) {
  if (busy.value) return;
  void router.push(deploymentPath + '/' + id);
}
function setMonth(m: string) {
  if (!busy.value && /^\d{4}-\d\d$/.test(m)) void router.push({ path: deploymentPath, query: { month: m } });
}
function changeMonth(delta: number) {
  const dt = new Date(month.value + '-01T00:00:00Z');
  dt.setUTCMonth(dt.getUTCMonth() + delta);
  setMonth(dt.toISOString().slice(0, 7));
}
watch(
  [() => route.params.roundId, () => route.query.month],
  () => {
    const id = String(route.params.roundId || '');
    const requested = id.slice(0, 7) || String(route.query.month || '');
    month.value = /^[1-9]\d{3}-(0[1-9]|1[0-2])$/.test(requested) ? requested : nowKst().slice(0, 7);
    if (id !== selected.value) selected.value = '';
    tab.value = Object.hasOwn(tabs, String(route.query.tab))
      ? (route.query.tab as keyof typeof tabs)
      : 'items';
    initial.value = String(route.query.srs || '')
      .split(',')
      .filter(Boolean);
    warning.value = '';
    void reload(id);
  },
  { immediate: true },
);
watch(tab, (value) => {
  if (round.value && route.path.startsWith(deploymentPath) && !loading.value)
    void router.replace({
      path: route.path,
      query: { ...route.query, tab: value, edition: undefined, srs: undefined },
    });
});
async function create() {
  busy.value = true;
  try {
    await api.post(url + '/months/' + month.value);
    await reload();
  } catch (e) {
    q.notify({ type: 'negative', message: deploymentError(e) });
  } finally {
    busy.value = false;
  }
}
const save: Save = async (path, data, method = 'post') => {
  const doc = round.value;
  if (!doc || busy.value || loading.value) return false;
  busy.value = true;
  warning.value = '';
  try {
    await api[method](url + '/' + doc.id + '/' + path, { version: doc.version, ...data });
    await reload();
    const unlinked = path.startsWith('items/') && data.action === 'remove';
    q.notify({
      message: unlinked
        ? '이 회차에서 SR 연결을 해제했습니다.'
        : data.action === 'confirm' && data.kind === 'RESULT'
          ? '배포결과서를 확정했습니다.'
          : '저장했습니다.',
      icon: 'check',
      position: 'bottom',
      timeout: 1200,
      group: 'release-saved',
      badgeClass: 'hidden',
    });
    return true;
  } catch (e) {
    warning.value = deploymentError(e);
    q.notify({ type: 'negative', message: warning.value });
    if ((e as { response?: { status: number } }).response?.status === 409) await reload();
    return false;
  } finally {
    busy.value = false;
  }
};
const cancelReason = ref('');
const loadingLeads = ref(false);
const dialogTitle = computed(() => (modal.value === 'cancel' ? '회차 취소' : '일정 설정'));
const timeKeys = ['start', 'end'] as const;
function timeInput(start: string, end: string) {
  return { start: start.slice(11, 16), end: end.slice(11, 16) };
}
type TimeInput = ReturnType<typeof timeInput>;
const schedule = ref({ lead_id: '', plan: timeInput('', ''), actual: timeInput('', '') });
const usePlan = ref(true);
const timeFields = computed(() => {
  const fields: { key: 'plan' | 'actual'; label: string; value: TimeInput }[] = [];
  if (before.value) fields.push({ key: 'plan', label: '계획', value: schedule.value.plan });
  if (canSetActual.value) fields.push({
    key: 'actual', label: '실제 배포', value: usePlan.value ? schedule.value.plan : schedule.value.actual,
  });
  return fields;
});
function updateTime(field: 'plan' | 'actual', key: keyof TimeInput, value: string) {
  if (field === 'actual' && usePlan.value) {
    schedule.value.actual = { ...schedule.value.plan };
    usePlan.value = false;
  }
  schedule.value[field][key] = value;
}
function timeChanged(key: 'plan' | 'actual') {
  const r = round.value;
  if (!r) return false;
  if (key === 'actual' && usePlan.value) return !!r.actualStart;
  const original = key === 'plan' ? timeInput(r.start, r.end) : timeInput(r.actualStart, r.actualEnd);
  const { start, end } = schedule.value[key];
  return original.start !== start || original.end !== end;
}
const planChanged = computed(() => before.value && timeChanged('plan'));
const scheduleError = computed(() => {
  for (const { key, label, value: { start, end } } of timeFields.value) {
    if (key === 'actual' && usePlan.value) continue;
    if (!start && !end && key === 'plan') continue;
    if (!start || !end) return label + ' 시작과 종료 시간을 모두 입력해 주세요.';
    if (end <= start && timeChanged(key)) return label + ' 종료 시간을 시작 시간보다 늦게 설정해 주세요.';
  }
  return '';
});
async function editSchedule() {
  const r = round.value;
  if (!r || !editableRound.value || busy.value || loading.value) return;
  schedule.value = { lead_id: r.leadId, plan: timeInput(r.start, r.end), actual: timeInput(r.actualStart, r.actualEnd) };
  usePlan.value = !r.actualStart;
  modal.value = 'edit';
  if (!manager.value || !before.value || loadingLeads.value) return;
  loadingLeads.value = true;
  try {
    leads.value = (await api.get(url + '/leads')).data;
  } catch (e) {
    q.notify({ type: 'negative', message: deploymentError(e) });
  } finally {
    loadingLeads.value = false;
  }
}
async function saveSettings() {
  let ok = false;
  if (modal.value === 'cancel') {
    if (!cancelReason.value.trim() || !manager.value || !before.value || !editableRound.value) return;
    ok = await save('phase', { action: 'cancel', reason: cancelReason.value.trim() });
  } else if (modal.value === 'edit') {
    if (scheduleError.value || !editableRound.value || !round.value) return;
    const day = round.value.deploymentDate;
    const data: Record<string, string> = {};
    if (manager.value && before.value && schedule.value.lead_id !== round.value.leadId) {
      data.lead_id = schedule.value.lead_id || '';
    }
    for (const { key, value } of timeFields.value) {
      // 기존에 자정을 넘겨 저장한 일정은 해당 시간을 수정할 때만 갱신한다.
      if (!timeChanged(key)) continue;
      const prefix = key === 'plan' ? '' : 'actual_';
      const clear = (key === 'actual' && usePlan.value) || !value.start;
      data[prefix + 'start'] = clear ? '' : day + 'T' + value.start;
      data[prefix + 'end'] = clear ? '' : day + 'T' + value.end;
    }
    ok = !Object.keys(data).length || await save('schedule', data, 'put');
  }
  if (ok) modal.value = '';
}
async function cancel() {
  if (reportPanel.value && !(await reportPanel.value.canLeave())) return;
  cancelReason.value = '';
  modal.value = 'cancel';
}
</script>
<style lang="scss">
.deployments {
  --dep-line: var(--bo-border);
  --dep-muted: var(--bo-muted);
  --dep-soft: color-mix(in srgb, var(--q-primary) 4%, var(--bo-surface));
  --dep-pad: 22px;
  color: var(--bo-text);
  .release-heading,
  .month-nav,
  .heading-actions,
  .round-top,
  .round-meta,
  .stage,
  .tab-copy,
  .release-nav,
  .release-toolbar {
    display: flex;
    align-items: center;
  }
  .gap {
    gap: 10px;
  }
  .muted,
  .empty {
    color: var(--dep-muted);
  }
  .nowrap {
    white-space: nowrap;
  }
  .wrap {
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }
  button {
    font-family: inherit;
  }
  button:focus-visible,
  a:focus-visible {
    outline: 2px solid var(--q-primary);
    outline-offset: 2px;
  }
  .inline-link {
    border: none;
    background: none;
    cursor: pointer;
    font: inherit;
    padding: 0;
    color: var(--q-primary);
    font-weight: 600;
  }
  .inline-link:hover {
    text-decoration: underline;
  }
  .release-heading {
    margin-bottom: 18px;
    gap: 16px;
    flex-wrap: wrap;
  }
  .bo-page-title {
    padding-right: 21px;
    position: relative;
  }
  .bo-page-title:after {
    content: '';
    border-right: 1px solid var(--bo-border-strong);
    height: 20px;
    position: absolute;
    right: 0;
    top: 50%;
    transform: translateY(-50%);
  }
  .heading-actions {
    margin-left: auto;
    gap: 10px;
    color: var(--dep-muted);
  }
  .month-nav {
    gap: 2px;
  }
  .month-nav .q-btn {
    color: var(--bo-secondary);
  }
  .month-label {
    display: flex;
    align-items: center;
    gap: 6px;
    border: none;
    background: transparent;
    color: inherit;
    font-weight: 680;
    font-size: 17px;
    cursor: pointer;
    padding: 6px 8px;
    letter-spacing: -0.4px;
    border-radius: 7px;
  }
  .month-label:hover {
    background: var(--bo-surface);
  }
  .month-label .q-icon {
    color: var(--dep-muted);
  }
  .release-calendar {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;
    margin-bottom: 20px;
  }
  .round-option {
    display: flex;
    align-items: center;
    position: relative;
    gap: 16px;
    min-width: 0;
    cursor: pointer;
    background: var(--bo-surface);
    color: inherit;
    border: 1px solid var(--dep-line);
    border-radius: var(--bo-radius);
    padding: 19px 21px;
    text-align: left;
    font-size: 14px;
    font-variant-numeric: tabular-nums;
  }
  .round-option:hover {
    border-color: var(--bo-border-strong);
  }
  .select-round {
    position: absolute;
    inset: 0;
    border-radius: inherit;
    cursor: pointer;
    border: 0;
    background: transparent;
  }
  .round-option.selected {
    background: var(--dep-soft);
    border-color: var(--q-primary);
    box-shadow: inset 0 0 0 0.5px var(--q-primary);
  }
  .round-option.selected .release-day {
    background: var(--q-primary);
    color: #fff;
  }
  .release-day {
    display: flex;
    align-items: center;
    justify-content: center;
    flex-direction: column;
    flex: 0 0 56px;
    height: 60px;
    border-radius: 10px;
    color: var(--bo-secondary);
    background: var(--bo-surface-subtle);
    font-size: 12px;
    font-weight: 500;
    line-height: 1.25;
  }
  .release-day strong {
    font-size: 24px;
    font-weight: 710;
    line-height: 1.16;
    letter-spacing: -0.6px;
  }
  .round-info {
    min-width: 0;
    flex: 1;
  }
  .round-top {
    gap: 11px;
  }
  .round-top b {
    font-size: 17px;
    font-weight: 700;
    letter-spacing: -0.4px;
  }
  .round-count {
    position: relative;
    font-size: 13px;
    color: var(--dep-muted);
    font-weight: 550;
    padding-left: 12px;
  }
  .round-count:before {
    content: '';
    position: absolute;
    top: 4px;
    bottom: 4px;
    left: 0;
    border-left: 1px solid var(--bo-border-strong);
  }
  .round-meta {
    font-size: 13px;
    color: var(--bo-secondary);
    margin-top: 6px;
  }
  .round-date {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    flex-wrap: wrap;
  }
  .time-pair {
    display: flex;
    flex-wrap: wrap;
    gap: 2px 14px;
    span { word-break: keep-all; }
  }
  .round-date .q-icon {
    color: var(--dep-muted);
  }
  button.round-date {
    position: relative;
    border: 0;
    background: transparent;
    padding: 3px 0;
    margin-block: -3px;
    color: inherit;
    text-align: left;
    font: inherit;
    cursor: pointer;
    &:hover, &:hover .q-icon, &:focus-visible {
      color: var(--q-primary);
    }
  }
  .round-status {
    display: flex;
    align-self: flex-start;
    align-items: center;
    gap: 8px;
    margin-top: 3px;
  }
  .round-more {
    color: var(--bo-secondary);
    margin: -7px -8px -7px 0;
    font-size: 12px;
  }
  .round-more .q-icon {
    font-size: 20px;
  }
  .date-prefix:not(.show-date) {
    display: none;
  }
  .stage {
    gap: 6px;
    font-size: 12px;
    font-weight: 650;
    color: var(--bo-muted);
    white-space: nowrap;
  }
  .stage:before {
    content: '';
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
  }
  .stage.DRAFT:before,
  .stage.REVIEW:before {
    background: #db8c21;
  }
  .stage.PLANNED {
    color: var(--q-primary);
  }
  .stage.CLOSED,
  .confirmed {
    color: var(--bo-success);
  }
  .release-panel {
    border: 1px solid var(--dep-line);
    background: var(--bo-surface);
    border-radius: var(--bo-radius);
    min-width: 0;
    overflow: clip;
  }
  .release-nav {
    border-bottom: 1px solid var(--dep-line);
    padding: 0 12px 0 8px;
    min-height: 57px;
  }
  .release-tabs {
    min-width: 0;
    flex: 1;
  }
  .release-tabs .q-tab {
    padding: 0 15px;
    min-height: 56px;
  }
  .release-tabs .q-tab--inactive {
    opacity: 1;
    color: var(--dep-muted);
  }
  .tab-copy {
    font-size: 14px;
    font-weight: 610;
    gap: 6px;
    letter-spacing: -0.2px;
  }
  .q-tab--active .tab-copy {
    font-weight: 700;
  }
  .tab-count,
  .draft-mark {
    background: var(--bo-surface-subtle);
    border-radius: 5px;
    padding: 1px 6px;
    line-height: 17px;
    font-size: 12px;
    color: var(--dep-muted);
    font-weight: 600;
  }
  .q-tab--active .tab-count,
  .q-tab--active .draft-mark {
    color: var(--bo-accent-ink);
    background: var(--bo-accent-soft);
  }
  .release-toolbar .q-btn .q-icon {
    font-size: 18px;
  }
  .release-toolbar {
    gap: 9px;
    flex-wrap: wrap;
    padding: 16px var(--dep-pad);
  }
  .release-toolbar .q-btn {
    font-size: 13px;
    min-height: 36px;
  }
  .release-toolbar .q-btn .q-icon.on-left {
    margin-right: 5px;
  }
  .release-toolbar .q-field .q-field__control,
  .release-toolbar .q-field .q-field__marginal {
    height: 36px;
    min-height: 36px;
  }
  .release-toolbar .q-field {
    font-size: 13px;
  }
  .release-toolbar .q-field__prepend {
    padding-right: 8px;
    color: var(--dep-muted);
  }
  .release-toolbar .q-btn--outline:not(.text-primary) {
    color: var(--bo-secondary);
  }
  .release-toolbar .q-btn--outline:before {
    border-color: var(--bo-border-strong);
  }
  .empty {
    text-align: center;
    padding: 60px 16px;
  }
  .empty h2,
  .empty b {
    font-size: 16px;
    line-height: 1.5;
    font-weight: 650;
    color: var(--bo-text);
    margin: 12px 0 4px;
    display: block;
  }
  .empty p {
    margin: 4px 0 18px;
    font-size: 13px;
  }
  .empty > .q-icon {
    color: var(--dep-muted);
  }
  .month-empty {
    padding-block: 90px;
  }
  .tone {
    display: inline-block;
    font-size: 12px;
    padding: 2px 7px;
    background: var(--bo-surface-subtle);
    color: var(--bo-secondary);
    border-radius: 5px;
    white-space: nowrap;
    font-weight: 600;
  }
  .MOVED {
    color: var(--bo-warning);
    background: color-mix(in srgb, var(--bo-warning) 9%, transparent);
  }
  .SUCCESS {
    color: var(--bo-success);
    background: color-mix(in srgb, var(--bo-success) 8%, transparent);
  }
  .FAILED,
  .ROLLBACK {
    color: var(--bo-danger);
    background: color-mix(in srgb, var(--bo-danger) 8%, transparent);
  }
  .data-table {
    overflow: auto;
  }
  .data-table table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
    text-align: left;
    line-height: 1.5;
  }
  .data-table th,
  .data-table td {
    padding: 13px 14px;
    border-bottom: 1px solid var(--dep-line);
    vertical-align: middle;
  }
  .data-table th:first-child,
  .data-table td:first-child {
    padding-left: var(--dep-pad);
  }
  .data-table th:last-child,
  .data-table td:last-child {
    padding-right: var(--dep-pad);
  }
  .data-table th {
    padding-block: 10px;
    color: var(--bo-muted);
    font-size: 12px;
    font-weight: 610;
    white-space: nowrap;
    background: var(--bo-surface-subtle);
    border-top: 1px solid var(--dep-line);
  }
  .data-table tr:last-child td {
    border-bottom: 0;
  }
  .data-table td {
    overflow-wrap: anywhere;
  }
  .data-table tr:hover td {
    background: var(--dep-soft);
  }
  .data-table a {
    font-weight: 600;
    text-decoration: none;
    color: var(--bo-text);
  }
  .data-table a:hover {
    color: var(--q-primary);
    text-decoration: underline;
  }
  @media (max-width: 1150px) {
    .release-calendar {
      gap: 10px;
    }
    .round-option {
      padding: 15px;
      gap: 12px;
    }
    .round-top {
      gap: 6px;
    }
    .round-count {
      padding-left: 8px;
    }
    .release-tabs .q-tab {
      padding-inline: 11px;
    }
  }
  @media (max-width: 850px) {
    --dep-pad: 16px;
    .release-heading {
      gap: 8px;
      margin-bottom: 14px;
    }
    .release-nav {
      padding: 0;
      min-height: 47px;
    }
    .release-tabs .q-tab {
      min-height: 46px;
    }
    .date-prefix:not(.show-date) {
      display: inline;
    }
    .time-pair {
      flex-basis: 100%;
      flex-direction: column;
      order: 1;
    }
    .release-calendar {
      margin-bottom: 14px;
    }
    .round-option {
      align-items: flex-start;
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 6px;
    }
    .round-info {
      display: contents;
    }
    .round-top {
      grid-area: 1/1;
    }
    .round-top b {
      font-size: 15px;
    }
    .round-meta {
      grid-area: 2/1/3/-1;
      margin: 0;
    }
    .round-status {
      grid-area: 1/2;
      margin-top: 2px;
    }
    .release-day {
      display: none;
    }
  }
  @media (max-width: 630px) {
    .release-heading {
      gap: 6px;
    }
    .bo-page-title {
      padding-right: 0;
    }
    .bo-page-title:after {
      display: none;
    }
    .month-nav {
      justify-content: space-between;
      order: 3;
      flex-basis: 100%;
    }
    .month-nav .month-label {
      font-size: 16px;
    }
    .month-nav .q-btn:last-child:not(.q-btn--round) {
      margin-left: auto;
    }
    .release-calendar {
      gap: 8px;
    }
    .round-option {
      display: flex;
      gap: 6px;
      flex-direction: column;
      position: relative;
      padding: 12px;
    }
    .round-top b {
      font-size: 14px;
    }
    .round-count {
      padding-left: 0;
      font-size: 12px;
    }
    .round-count:before {
      display: none;
    }
    .round-top {
      width: 100%;
      flex-wrap: wrap;
      row-gap: 2px;
      justify-content: space-between;
    }
    .round-meta {
      flex-direction: column;
      align-items: flex-start;
      font-size: 12px;
    }
    .round-date {
      align-items: flex-start;
      gap: 2px 5px;
    }
    .round-date .date-prefix {
      font-weight: 600;
    }
    .round-status {
      margin-top: auto;
      width: 100%;
      justify-content: space-between;
      min-height: 25px;
    }
    .release-toolbar {
      padding: 12px;
    }
    .release-tabs .q-tab {
      padding-inline: 10px;
    }
    .tab-copy {
      font-size: 13px;
    }
  }
  @media (max-width: 500px) {
    .release-tabs .q-tab {
      padding-inline: 5px;
    }
    .tab-copy {
      gap: 3px;
    }
    .tab-count,
    .draft-mark {
      padding-inline: 3px;
    }
  }
  @media (max-width: 370px) {
    .release-tabs .q-tab {
      padding-inline: 3px;
    }
    .tab-copy {
      font-size: 12px;
    }
  }
}
.release-month-picker {
  padding: 12px;
  width: 270px;
}
.month-options {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 4px;
}
.release-menu {
  min-width: 154px;
  padding-block: 4px;
  font-size: 14px;
}
.release-menu .q-item {
  min-height: 40px;
}
.release-menu .q-item__section--avatar {
  min-width: 28px;
  padding-right: 9px;
}
.release-menu .q-icon {
  font-size: 18px;
}
.deployment-dialog {
  width: 540px;
  max-width: 96vw;
}
.deployment-dialog .q-card__section:has(.text-h6) {
  padding: 22px 22px 16px;
}
.deployment-dialog .text-h6 {
  font-size: 18px;
  line-height: 1.5;
  letter-spacing: -0.4px;
  font-weight: 680;
}
.deployment-dialog .q-card__actions {
  padding: 14px 22px;
  gap: 6px;
  border-top: 1px solid var(--bo-border);
}
.deployment-dialog .q-card__section p {
  font-size: 13px;
  color: var(--bo-muted);
  margin: 6px 0 14px;
}
.round-menu {
  padding: 5px;
  min-width: 165px;
  .q-item {
    padding: 0 12px;
    border-radius: 6px;
  }
  .q-separator {
    margin: 4px 8px;
  }
}
.deployment-dialog.round-dialog {
  width: 576px;
  max-width: calc(100vw - 32px);
  color: var(--bo-text);
  border-radius: 14px;
  &.compact-round {
    width: 440px;
  }
  .round-dialog-heading, .schedule-options, .schedule-lead {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }
  .round-dialog-heading {
    padding: 22px 24px 0;
    align-items: flex-start;
    .q-btn {
      margin: -5px -6px 0 0;
      color: var(--bo-muted);
    }
  }
  .round-context {
    color: var(--bo-muted);
    font-size: 13px;
    font-weight: 550;
  }
  h2 {
    margin: 3px 0 0;
    font-size: 21px;
    line-height: 1.4;
    letter-spacing: -0.5px;
    font-weight: 700;
  }
  .round-dialog-body {
    padding: 18px 24px 22px;
  }
  .round-dialog-body p {
    color: var(--bo-secondary);
    font-size: 14px;
    line-height: 1.65;
    margin: 0 0 15px;
    text-wrap: pretty;
    word-break: keep-all;
  }
  .deployment-day, .time-header, .signed-time {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--bo-secondary);
    strong { font-weight: 650; color: var(--bo-text); }
  }
  .deployment-day {
    padding: 11px 14px;
    border-radius: 7px;
    background: var(--bo-surface-subtle);
    span { margin-left: auto; font-size: 13px; }
  }
  .signed-time { justify-content: space-between; margin-top: 18px; }
  .round-dialog-body .original-day {
    margin: 7px 0 0;
    font-size: 12px;
    color: var(--bo-warning);
  }
  .time-header {
    margin-top: 14px;
    justify-content: space-between;
    min-height: 30px;
    .q-btn, span { font-size: 12px; }
  }
  .schedule-inputs {
    display: grid;
    align-items: center;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
    margin-top: 5px;
    input {
      min-width: 0;
      font-size: 14px;
    }
  }
  .schedule-options {
    color: var(--bo-muted);
    font-size: 12px;
    min-height: 36px;
    .q-btn {
      font-size: inherit;
      flex-shrink: 0;
    }
  }
  .schedule-lead {
    border-top: 1px solid var(--bo-border);
    padding-top: 16px;
    margin-top: 7px;
    color: var(--bo-secondary);
    strong {
      color: var(--bo-text);
      font-weight: 600;
    }
  }
  .delegation {
    margin-top: 14px;
    summary {
      display: flex;
      align-items: center;
      gap: 3px;
      width: fit-content;
      cursor: pointer;
      font-size: 13px;
      color: var(--bo-secondary);
    }
    summary::-webkit-details-marker {
      display: none;
    }
    &[open] summary .q-icon {
      transform: rotate(90deg);
    }
    .q-field {
      margin-top: 10px;
    }
  }
  .q-card__actions {
    padding: 14px 24px;
  }
  @media (max-width: 600px) {
    .schedule-inputs {
      .q-field__control { padding: 0 7px; }
    }
    .round-dialog-heading, .round-dialog-body, .q-card__actions {
      padding-inline: 18px;
    }
  }
}
</style>
