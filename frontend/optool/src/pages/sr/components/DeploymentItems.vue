<template>
  <div class="release-toolbar target-tools">
    <q-input
      class="target-search"
      :disable="busy"
      dense
      outlined
      v-model="filter"
      placeholder="SR 번호 또는 제목 검색"
      aria-label="배포 대상 검색"
      @update:model-value="remember"
    >
      <template #prepend><q-icon name="search" size="19px" /></template>
      <template v-if="filter" #append
        ><q-btn
          flat
          round
          dense
          size="sm"
          icon="close"
          aria-label="검색어 지우기"
          @click="
            filter = '';
            remember();
          "
      /></template>
    </q-input>
    <span v-if="filter" class="muted text-caption">{{ rows.length }}건</span>
    <q-space />
    <q-btn
      v-if="addable"
      :disable="busy"
      color="primary"
      unelevated
      icon="add"
      label="SR 편성"
      @click="begin([])"
    />
  </div>
  <div class="data-table deployment-targets">
    <table v-if="rows.length" aria-label="배포 대상 SR">
      <thead>
        <tr>
          <th class="sequence">순서</th>
          <th>서비스 요청</th>
          <th>요청자</th>
          <th>담당자</th>
          <th class="sr-status">SR 상태</th>
          <template v-if="job">
            <th v-for="(label, kind) in workLabels" :key="kind">{{ label }}</th>
          </template>
          <th v-if="showOutcome">배포 결과</th>
          <th v-if="showActions" class="actions" aria-label="작업"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.srId">
          <td class="sequence">{{ targets.indexOf(r) + 1 }}</td>
          <td class="request-cell">
            <router-link :to="'/pm/sr/' + r.srId" @click="remember">{{ r.title }}</router-link>
            <div class="request-code">
              {{ r.srNo }}<span v-if="r.system">{{ r.system }}</span>
            </div>
            <div v-if="r.blocked" class="text-negative">{{ r.blocked }} · 실행 제외</div>
            <div v-if="r.addedReason" class="muted">추가 · {{ r.addedReason }}</div>
            <button
              v-if="r.fromRound"
              type="button"
              class="inline-link"
              @click="emit('open', r.fromRound)"
            >
              {{ roundName(r.fromRound) }}에서 이동
            </button>
          </td>
          <td class="requester">
            <span class="dep-mobile">요청자 </span>{{ r.requesterName || '—' }}
          </td>
          <td class="assignee">
            <span class="dep-mobile">담당자 </span>{{ r.assignee || '미배정' }}
          </td>
          <td class="sr-status">
            <SrStatusCell
              :sr-id="r.srId"
              :sr-no="r.srNo"
              :status="r.status"
              :targets="round.statusTargets"
              :disable="!write || busy || !!r.statusReadOnly"
              @saving="emit('statusBusy', $event)"
              @changed="emit('statusChanged', r.srId, $event)"
            />
          </td>
          <template v-if="job">
            <td v-for="(label, kind) in workLabels" :key="kind" class="work-cell" :class="kind">
              <span class="dep-mobile">{{ label }} </span>
              <button
                v-if="linksFor(r, kind).length || canLink(r, kind)"
                class="doc-ref"
                :class="{ attached: linksFor(r, kind).length }"
                type="button"
                :aria-label="
                  r.srNo +
                  ' ' +
                  label +
                  (linksFor(r, kind).length ? ' ' + linksFor(r, kind).length + '건' : ' 연결')
                "
                :title="
                  linksFor(r, kind)
                    .map((l) => l.title)
                    .join(', ') || label + ' 연결'
                "
                :disabled="busy"
                @click="work = { srId: r.srId, kind }"
              >
                <template v-if="linksFor(r, kind).length">
                  <q-icon name="attach_file" size="15px" />{{ linksFor(r, kind).length }}건
                </template>
                <template v-else><q-icon name="add" size="15px" />연결</template>
              </button>
              <span
                v-if="!linksFor(r, kind).length && note(r, kind)"
                class="document-note"
                :title="r.documentNote"
              >
                {{ note(r, kind) }}
              </span>
              <span v-else-if="!linksFor(r, kind).length && !canLink(r, kind)" class="muted"
                >—</span
              >
            </td>
          </template>
          <td v-if="showOutcome" class="outcome-cell">
            <span v-if="r.result" class="tone" :class="r.result.outcome">{{
              outcomes[r.result.outcome]
            }}</span>
            <span v-if="r.result?.at" class="q-ml-xs">{{
              displayTime(r.result.at).slice(r.result.at.startsWith(round.deploymentDate) ? 11 : 5)
            }}</span>
            <div v-if="r.result && (r.result.note || !r.applied)" class="result-detail">
              <template v-if="!r.applied && round.phase !== 'CLOSED'">
                {{ r.processing ? '처리 중' : '임시 저장' }}
                <template v-if="r.result.note"> · </template>
              </template>
              {{ r.result.note }}
            </div>
            <div v-else-if="r.processing" class="result-detail">반영 중</div>
            <div v-if="r.error" class="text-negative">{{ r.error }}</div>
            <button v-if="r.to" class="inline-link" type="button" @click="emit('open', r.to)">
              {{ roundName(r.to) }} 이동
            </button>
          </td>
          <td v-if="showActions" class="actions">
            <template v-if="write && authorized(r)">
              <q-btn v-if="r.moving" dense flat label="이월 재시도" @click="resume(r)" />
              <q-btn
                v-else-if="canManage(r)"
                dense
                round
                flat
                icon="more_horiz"
                :aria-label="r.srNo + ' 관리'"
                :disable="busy"
              >
                <q-menu auto-close anchor="bottom right" self="top right">
                  <q-list class="release-menu">
                    <q-item v-if="before && round.canControl" clickable @click="change('order', r)"
                      ><q-item-section avatar><q-icon name="edit" /></q-item-section
                      ><q-item-section>편집</q-item-section></q-item
                    >
                    <q-item
                      v-if="canMove(r)"
                      clickable
                      @click="change('move', r)"
                      ><q-item-section avatar><q-icon name="event_repeat" /></q-item-section
                      ><q-item-section>{{ retry(r) ? '재배포' : '이월' }}</q-item-section></q-item
                    >
                    <template v-if="canUnlink(r)">
                      <q-separator v-if="(before && round.canControl) || canMove(r)" spaced />
                      <q-item clickable class="text-negative" @click="change('remove', r)">
                        <q-item-section avatar><q-icon name="link_off" /></q-item-section>
                        <q-item-section>연결 해제</q-item-section>
                      </q-item>
                    </template>
                  </q-list>
                </q-menu>
              </q-btn>
            </template>
          </td>
        </tr>
      </tbody>
    </table>
    <div v-else class="empty">
      <q-icon :name="filter ? 'search_off' : 'playlist_add'" size="32px" />
      <b>{{ filter ? '검색 결과가 없습니다' : '편성된 SR이 없습니다' }}</b>
      <span v-if="!filter && addable">SR 편성에서 이번 회차에 배포할 요청을 선택하세요.</span>
    </div>
  </div>
  <div
    v-for="r in round.items.filter((i) => i.preMove || i.incoming)"
    :key="r.srId"
    class="row gap items-center q-mt-sm muted"
  >
    {{ r.srNo }} · {{ r.incoming ? '이동 대기' : '편성 전 이월' }} {{ r.moveReason }}
    <q-btn
      v-if="r.to || r.fromRound"
      flat
      dense
      color="primary"
      :label="roundName(r.to || r.fromRound || '')"
      @click="emit('open', r.to || r.fromRound || '')"
    />
    <q-btn v-if="r.incoming && write" flat dense label="이동 재시도" @click="emit('resume', r)" />
  </div>
  <DeploymentWorkLinkDialog
    v-if="job && work && workTarget"
    :target="workTarget"
    :kind="work.kind"
    :linked="linksFor(workTarget, work.kind)"
    :plans="linksFor(workTarget, 'PLAN')"
    :editable="canLink(workTarget, work.kind)"
    :busy="busy"
    :save="save"
    @reload="emit('reload')"
    @close="work = null"
  />
  <q-dialog v-model="picker" :persistent="busy">
    <q-card class="deployment-dialog sr-picker" style="width: 760px">
      <q-card-section>
        <div class="text-h6">{{ roundName(round.id) }} · SR 편성</div>
        <div class="picker-search">
          <q-field v-model="search" outlined dense clearable>
            <template #prepend><q-icon name="search" /></template>
            <template #control="{ id }">
              <input
                :id="id"
                class="q-field__input self-center"
                :value="search"
                :placeholder="
                  review ? '확인 대상에서 번호 또는 제목 검색' : 'SR 번호 또는 제목 검색'
                "
                aria-label="SR 번호·제목"
                maxlength="200"
                @input="syncSearchInput"
              />
            </template>
          </q-field>
          <q-toggle v-model="review" label="별도 확인 대상" />
        </div>
        <div class="picker-hint" role="status">
          <template v-if="review"
            >최종 완료 후 미배포 또는 배포 일시가 맞지 않는 요청입니다.</template
          >
          <template v-else>이미 편성된 SR은 목록에서 제외됩니다.</template>
        </div>
        <q-linear-progress v-if="loading" class="picker-progress" size="2px" indeterminate />
      </q-card-section>
      <q-list ref="pickerList" separator class="scroll picker-list" :aria-busy="loading">
        <q-item v-for="c in candidates" :key="c.srId">
          <q-item-section side
            ><q-checkbox
              v-model="ids"
              :val="c.srId"
              :aria-label="c.srNo"
              :aria-describedby="!authorized(c) ? 'restriction-' + c.srId : undefined"
              :disable="!authorized(c) && !ids.includes(c.srId)"
          /></q-item-section>
          <q-item-section>
            <q-item-label
              ><router-link :to="'/pm/sr/' + c.srId">{{ c.srNo }}</router-link> ·
              {{ c.title }}</q-item-label
            >
            <q-item-label caption>
              {{
                [c.system, c.assignee || '미배정', SR_STATUS_LABEL[c.status]]
                  .filter(Boolean)
                  .join(' · ')
              }}
            </q-item-label>
            <q-item-label
              v-if="!authorized(c)"
              :id="'restriction-' + c.srId"
              caption
              class="picker-reason"
            >
              본인 담당 SR만 편성할 수 있습니다.
            </q-item-label>
          </q-item-section>
          <q-item-section side
            >희망 {{ c.desired || '미지정'
            }}<span v-if="late(c)" class="text-negative">희망일 초과</span></q-item-section
          >
        </q-item>
        <q-item v-if="!candidates.length && !loading" class="picker-empty">
          <q-item-section>{{
            keyword ? '검색 결과가 없습니다.' : '조건에 맞는 SR이 없습니다.'
          }}</q-item-section>
        </q-item>
        <q-btn
          v-if="more"
          flat
          color="primary"
          label="더 보기"
          :disable="loading"
          @click="load(true)"
        />
      </q-list>
      <q-card-actions align="right">
        <div class="picker-count">
          <span
            >{{ ids.length }}건 선택 · 대상 {{ round.count }} →
            {{ round.count + ids.length }}건</span
          >
          <q-btn v-if="ids.length" flat dense label="선택 해제" @click="ids = []" />
        </div>
        <q-space /><q-btn flat label="닫기" v-close-popup /><q-btn
          color="primary"
          unelevated
          label="편성 저장"
          :disable="!ids.length"
          :loading="busy"
          @click="add"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
  <q-dialog v-model="dialog" :persistent="busy">
    <q-card v-if="item" class="deployment-dialog">
      <q-card-section class="q-gutter-y-md">
        <template v-if="action === 'remove'">
          <div class="text-h6">SR 연결 해제</div>
          <div class="remove-target">
            <span>{{ roundName(round.id) }} · {{ item.srNo }}</span>
            <strong>{{ item.title }}</strong>
          </div>
          <div class="remove-note">
            이 회차의 배포 대상에서 뺍니다. 필요하면 다시 편성할 수 있습니다.
            <span v-if="working">결과서 초안에서 이 SR의 내용이 삭제되고 자동 완료 대상에서도 빠집니다.</span>
            <span v-if="linkedDocuments">{{ linkedDocuments }}의 연결만 해제되며 원본은 유지됩니다.</span>
            <span v-if="round.phase === 'PLANNED'">연결 해제 후 계획서를 다시 확정해야 결과서를 작성할 수 있습니다.</span>
          </div>
        </template>
        <template v-else>
          <div class="text-h6">
            {{ item.srNo }} ·
            {{ action === 'order' ? '편성 편집' : retry(item) ? '재배포' : '이월' }}
          </div>
          <div>{{ item.title }}</div>
        </template>
        <template v-if="action === 'order'">
          <q-input
            v-model.number="position"
            type="number"
            min="1"
            :max="targets.length"
            outlined
            label="배포 순서"
          />
          <q-input
            v-model="scheduled"
            type="time"
            clearable
            outlined
            stack-label
            label="개별 예정 시간"
            :hint="(nextDay ? round.end.slice(0, 10) : round.deploymentDate) + ' · 비우면 계획 시간을 따릅니다.'"
          />
          <q-checkbox v-if="overnight && scheduled" v-model="nextDay" label="다음 날 배포" />
          <q-input v-model="documentNote" outlined label="작업계획서 미연결 사유" />
          <q-btn dense flat label="해당 없음으로 입력" @click="documentNote = '해당 없음'" />
        </template>
        <template v-else-if="action === 'move'">
          <q-select
            outlined
            v-model="destination"
            label="이후 회차"
            :options="future"
            :option-label="roundName"
          >
            <template #no-option><q-item>이후에 편성 중인 회차가 없습니다.</q-item></template>
          </q-select>
          <q-input v-model="reason" outlined label="사유 (필수)" maxlength="5000" />
        </template>
      </q-card-section>
      <q-card-actions align="right"
        ><q-btn flat label="취소" :disable="busy" v-close-popup /><q-btn
          unelevated
          :color="action === 'remove' ? 'negative' : 'primary'"
          :label="action === 'remove' ? '연결 해제' : '저장'"
          :loading="busy"
          :disable="action === 'move' && (!reason.trim() || !destination)"
          @click="commit"
      /></q-card-actions>
    </q-card>
  </q-dialog>
</template>
<script setup lang="ts">
import { computed, ref, shallowRef, watch, onMounted, nextTick } from 'vue';
import { useQuasar, type QList } from 'quasar';
import { useAuthStore } from 'src/stores/auth';
import { api } from 'src/boot/axios';
import { SR_STATUS_LABEL, type SRStatus } from 'src/services/sr';
import SrStatusCell from './SrStatusCell.vue';
import {
  srDeploymentApi as url,
  deploymentError,
  visibleTargets,
  roundName,
  displayTime,
  outcomes,
  workLabels,
  type Kind,
  type WorkLink,
  type Detail,
  type Round,
  type Target,
  type Save,
  type Candidate,
} from 'src/services/srDeployments';
import DeploymentWorkLinkDialog from './DeploymentWorkLinkDialog.vue';
const props = defineProps<{
  round: Detail;
  rounds: Round[];
  save: Save;
  busy: boolean;
  write: boolean;
  initial: string[];
}>();
const emit = defineEmits<{
  reload: [];
  open: [string];
  resume: [Target];
  picked: [];
  statusBusy: [pending: boolean];
  statusChanged: [id: string, status: SRStatus];
}>();
const auth = useAuthStore(),
  q = useQuasar();
const targets = computed(() => visibleTargets(props.round));
const filter = ref(''),
  storageKey = 'deploy-filter-' + props.round.id;
function remember() {
  history.replaceState(
    { ...history.state, [storageKey]: { filter: filter.value, y: window.scrollY } },
    '',
  );
}
const rows = computed(() =>
  targets.value.filter((r) =>
    (r.srNo + ' ' + r.title).toLowerCase().includes(filter.value.trim().toLowerCase()),
  ),
);
const future = computed(() =>
  props.rounds
    .filter((r) => r.id > props.round.id && r.phase === 'DRAFT')
    .map((r) => r.id)
    .sort(),
);
const before = computed(() => ['DRAFT', 'PLANNED'].includes(props.round.phase));
const working = computed(() => props.round.phase === 'REVIEW');
const addable = computed(
  () => props.write && (before.value || (working.value && props.round.canControl)),
);
function authorized(c: Candidate) {
  return props.round.canControl || auth.me?.id === c.assigneeId;
}
function late(r: Candidate) {
  return r.desired && props.round.deploymentDate > r.desired;
}
function retry(r: Target) {
  return r.applied && ['FAILED', 'ROLLBACK'].includes(r.result?.outcome || '');
}
const job = computed(() => auth.me?.isAdmin || auth.me?.permissions?.includes('job'));
const showOutcome = computed(() =>
  targets.value.some((r) => r.result || r.processing || r.error),
);
const showActions = computed(
  () => props.write && targets.value.some((r) => authorized(r) && (r.moving || canManage(r))),
);
function canUnlink(r: Target) {
  const skipped = working.value && !r.completed && r.result?.outcome === 'SKIPPED';
  return addable.value && (!r.applied || skipped);
}
function canMove(r: Target) {
  return !r.blocked && (r.applied ? retry(r) : before.value || working.value);
}
function canManage(r: Target) {
  return (
    !r.processing &&
    !r.to &&
    props.round.phase !== 'CANCELLED' &&
    (canUnlink(r) || canMove(r))
  );
}
const work = ref<{ srId: string; kind: Kind } | null>(null);
const workTarget = computed(() => targets.value.find((r) => r.srId === work.value?.srId));
const documents = computed(() => {
  const grouped = new Map<string, Record<Kind, WorkLink[]>>();
  for (const link of props.round.links) {
    for (const id of link.srIds) {
      const byKind = grouped.get(id) ?? { PLAN: [], RESULT: [] };
      byKind[link.kind].push(link);
      grouped.set(id, byKind);
    }
  }
  return grouped;
});
function linksFor(r: Target, kind: Kind) {
  return documents.value.get(r.srId)?.[kind] ?? [];
}
function canLink(r: Target, kind: Kind) {
  return (
    props.write &&
    authorized(r) &&
    !r.moving &&
    (before.value || (kind === 'RESULT' && working.value))
  );
}
function note(r: Target, kind: Kind) {
  if (kind !== 'PLAN' || !r.documentNote) return '';
  return r.documentNote === '해당 없음' ? r.documentNote : '사유 기재';
}
const picker = ref(false),
  search = ref<string | null>(''),
  review = ref(false),
  loading = ref(false),
  more = ref(false);
const pickerList = ref<QList>();
const candidates = shallowRef<Candidate[]>([]),
  ids = ref<string[]>([]),
  reason = ref('');
// 한글 조합이 끝나기 전에도 입력란에 보이는 글자를 검색에 사용한다.
function syncSearchInput(event: Event) {
  if (event.target instanceof HTMLInputElement) search.value = event.target.value;
}
const keyword = computed(() => search.value?.trim() || '');
let request: AbortController;
watch([picker, review, keyword], ([open, checking, text], [wasOpen, wasChecking], onCleanup) => {
  if (!open) return;
  const sameList = wasOpen && checking === wasChecking;
  if (!sameList) {
    candidates.value = [];
    more.value = false;
  }
  loading.value = true;
  const controller = new AbortController();
  request = controller;
  let timer: number | undefined;
  if (sameList && text) timer = window.setTimeout(() => void load(), 180);
  else void load();
  onCleanup(() => {
    window.clearTimeout(timer);
    controller.abort();
  });
});
async function load(append = false) {
  const { signal } = request;
  loading.value = true;
  try {
    const { data } = await api.get<{ items: Candidate[]; more: boolean }>(url + '/candidates', {
      params: {
        search: keyword.value,
        review: review.value,
        offset: append ? candidates.value.length : 0,
      },
      signal,
    });
    if (signal.aborted) return;
    candidates.value = append ? [...candidates.value, ...data.items] : data.items;
    more.value = data.more;
    if (!append && pickerList.value) pickerList.value.$el.scrollTop = 0;
  } catch (e) {
    if (signal.aborted) return;
    if (!append) {
      candidates.value = [];
      more.value = false;
    }
    q.notify({ type: 'negative', message: deploymentError(e) });
  } finally {
    if (!signal.aborted) loading.value = false;
  }
}
function begin(selected: string[]) {
  ids.value = [...selected];
  search.value = '';
  review.value = false;
  picker.value = true;
}
onMounted(() => {
  const stored = history.state?.[storageKey];
  if (stored) {
    filter.value = stored.filter;
    void nextTick(() => window.scrollTo(0, stored.y));
  }
  if (props.initial.length && addable.value) {
    begin(props.initial);
    emit('picked');
  }
});
async function add() {
  if (await props.save('items', { ids: ids.value })) picker.value = false;
}
const dialog = ref(false),
  item = ref<Target>(),
  action = ref(''),
  scheduled = ref(''),
  nextDay = ref(false),
  documentNote = ref(''),
  destination = ref(''),
  position = ref(1);
const overnight = computed(() => !!props.round.end && props.round.end.slice(0, 10) !== props.round.deploymentDate);
const linkedDocuments = computed(() => {
  if (!item.value || !job.value) return '';
  const links = documents.value.get(item.value.srId);
  if (!links) return '';
  return (['PLAN', 'RESULT'] as const)
    .filter((kind) => links[kind].length)
    .map((kind) => workLabels[kind] + ' ' + links[kind].length + '건')
    .join(', ');
});
function change(mode: string, r: Target) {
  item.value = r;
  action.value = mode;
  scheduled.value = r.scheduled.slice(11, 16);
  nextDay.value = overnight.value && r.scheduled.slice(0, 10) === props.round.end.slice(0, 10);
  documentNote.value = r.documentNote;
  position.value = targets.value.indexOf(r) + 1;
  reason.value = '';
  destination.value = future.value[0] || '';
  dialog.value = true;
}
async function commit() {
  if (!item.value || props.busy) return;
  const version = props.round.version;
  const path = 'items/' + item.value.srId;
  if (action.value === 'remove') {
    const ok = await props.save(path, { action: 'remove' }, 'put');
    if (ok || props.round.version !== version) dialog.value = false;
    return;
  }
  const ok =
    action.value === 'move'
      ? await props.save(path + '/move', { reason: reason.value, target: destination.value })
      : await props.save(
          path,
          {
            action: action.value,
            position: position.value,
            scheduled: scheduled.value
              ? (nextDay.value && overnight.value ? props.round.end.slice(0, 10) : props.round.deploymentDate) + 'T' + scheduled.value
              : '',
            document_note: documentNote.value,
          },
          'put',
        );
  if (ok) dialog.value = false;
}
function resume(r: Target) {
  void props.save('items/' + r.srId + '/move', { target: r.moving, reason: r.moveReason });
}
</script>

<style lang="scss" scoped>
.remove-target {
  display: grid;
  gap: 4px;
  border-radius: var(--bo-control-radius);
  background: var(--bo-surface-subtle);
  padding: 12px 14px;
  overflow-wrap: anywhere;
  span {
    color: var(--bo-secondary);
    font-size: 13px;
  }
}
.remove-note {
  line-height: 1.7;
  word-break: keep-all;
  span {
    display: block;
  }
}
.target-search {
  width: min(280px, 100%);
}
.sr-picker {
  display: flex;
  flex-direction: column;
  > .q-card__section,
  > .q-card__actions {
    flex: none;
  }
}
.picker-count {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 32px;
}
.picker-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  margin-top: 14px;
}
.picker-hint {
  margin-top: 8px;
  color: var(--bo-muted);
  font-size: 13px;
  word-break: keep-all;
}
.picker-progress {
  position: absolute;
  inset: auto 0 0;
  animation: picker-progress-in 120ms 240ms backwards;
}
@keyframes picker-progress-in {
  from {
    opacity: 0;
  }
}
.picker-list {
  height: 43dvh;
  min-height: 96px;
  border-top: 1px solid var(--bo-border);
  overflow-wrap: anywhere;
  overscroll-behavior: contain;
}
.picker-empty {
  height: 100%;
  text-align: center;
  color: var(--bo-muted);
}
.picker-reason {
  color: var(--bo-warning);
}
@media (max-width: 560px) {
  .picker-count {
    flex-basis: 100%;
    justify-content: space-between;
  }
  .picker-search {
    grid-template-columns: minmax(0, 1fr);
    gap: 4px;
  }
  .picker-list :deep(.q-item) {
    flex-wrap: wrap;
    padding-inline: 12px;
  }
  .picker-list :deep(.q-item__section--side:last-child) {
    flex: 1 0 100%;
    flex-direction: row;
    justify-content: flex-start;
    gap: 8px;
    margin-top: 4px;
    padding-left: 56px;
    font-size: 12px;
  }
}
.dep-mobile {
  display: none;
}
.deployment-targets {
  .sequence {
    width: 68px;
    text-align: center;
    color: var(--bo-muted);
    font-variant-numeric: tabular-nums;
  }
  .request-cell {
    width: 32%;
    min-width: 175px;
  }
  .request-cell a {
    font-size: 14px;
    letter-spacing: -0.1px;
  }
  .request-code,
  .result-detail {
    font-size: 12px;
    color: var(--bo-muted);
    margin-top: 3px;
  }
  .request-code span:before {
    content: '·';
    margin: 0 7px;
  }
  .requester,
  .assignee {
    max-width: 140px;
    overflow-wrap: anywhere;
  }
  .sr-status {
    text-align: center;
    white-space: nowrap;
  }
  .work-cell {
    white-space: nowrap;
  }
  .document-note {
    display: block;
    font-size: 12px;
    color: var(--bo-muted);
  }
  .doc-ref {
    display: inline-flex;
    gap: 3px;
    align-items: center;
    background: none;
    color: var(--bo-muted);
    border: 0;
    cursor: pointer;
    font: inherit;
    white-space: nowrap;
    padding: 4px 0;
  }
  .doc-ref:hover,
  .doc-ref:focus-visible,
  .doc-ref.attached {
    color: var(--q-primary);
    font-weight: 600;
  }
  .outcome-cell {
    min-width: 130px;
    max-width: 220px;
  }
  .actions {
    width: 56px;
    text-align: right;
    color: var(--bo-muted);
    padding-block: 6px;
  }
}
@media (max-width: 760px) {
  .target-tools .target-search {
    flex: 1;
    min-width: 160px;
  }
  .target-tools .q-space {
    display: none;
  }
  .deployment-targets {
    table,
    tbody {
      display: block;
    }
    thead {
      position: absolute;
      width: 1px;
      height: 1px;
      clip-path: inset(50%);
      overflow: hidden;
    }
    tr {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto auto;
      gap: 5px 10px;
      border-top: 1px solid var(--dep-line);
      padding: 15px var(--dep-pad);
    }
    tr td {
      display: block;
      min-width: 0 !important;
      max-width: none !important;
      border: none !important;
      padding: 0 !important;
      white-space: normal;
    }
    tr .sequence {
      display: none;
    }
    .request-cell {
      grid-area: 1/1/2/3;
      width: auto;
      margin-bottom: 5px;
    }
    .actions {
      grid-area: 1/3;
      width: auto;
    }
    .requester {
      grid-area: 2/1;
    }
    .assignee {
      grid-area: 3/1;
    }
    .sr-status {
      grid-area: 2/2/4/4;
      align-self: center;
      text-align: right;
    }
    tr .work-cell {
      grid-area: 4/1;
      display: flex;
      align-items: center;
      gap: 0 5px;
      flex-wrap: wrap;
      align-self: start;
      font-size: 12px;
      white-space: normal;
    }
    .document-note {
      flex-basis: 100%;
    }
    tr .work-cell.RESULT {
      grid-area: 4/2/5/4;
      justify-content: flex-end;
    }
    .doc-ref {
      padding: 6px 0;
      color: var(--q-primary);
    }
    .outcome-cell:empty {
      display: none;
    }
    .outcome-cell {
      grid-column: 1/-1;
      margin-top: 4px;
    }
    .dep-mobile {
      display: inline;
      color: var(--bo-muted);
    }
  }
}
</style>
