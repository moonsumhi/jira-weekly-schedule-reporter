<template>
  <PmConfirmPanel v-if="pending" title="연결 해제" :message="pending.message" action="해제"
    :busy="unlinking" @cancel="cancel" @confirm="confirmUnlink" />
  <q-card v-else class="annual-detail" :class="{ compact: !row.linked }">
    <q-card-section class="bo-dialog-heading">
      <div class="row items-center no-wrap">
        <div class="col row items-center">
          <span class="category">{{ row.year }}년 · {{ row.category }}</span>
          <span v-if="created && !row.linked" class="saved" role="status"><q-icon name="check_circle" /> 업무 등록 완료</span>
          <q-badge v-else :color="stateColors[row.state]">{{ workLabel(row.state) }}</q-badge>
          <q-badge v-if="!row.active" color="grey-5">미사용</q-badge>
        </div>
        <q-btn v-if="row.editable" dense flat class="edit-work" icon="edit" label="업무 수정" @click="emit('edit')" />
        <q-btn round dense flat icon="close" @click="cancel" aria-label="닫기" />
      </div>
      <h2 id="annual-detail-title">{{ row.name }}</h2>
      <div class="meta">
        <span><q-icon name="person_outline" /> 관리 담당자 <b>{{ row.owner }}</b></span>
        <span v-if="row.plannedMonth"><q-icon name="event" /> 계획 월 <b>{{ row.plannedMonth }}월</b></span>
        <span v-if="row.linked"><q-icon name="link" /> {{ row.type }}</span>
        <span v-if="row.target != null"><q-icon name="flag" /> 연간 목표 <b>{{ row.target }}회</b></span>
      </div>
    </q-card-section>
    <q-card-section class="scroll detail-body">
      <p v-if="row.description" class="description">{{ row.description }}</p>
      <p v-if="row.restricted" class="muted">프로젝트 접근 권한이 있는 일정만 표시합니다.</p>
      <div v-if="!row.linked && row.editable && row.active" class="choices">
        <h3>어떤 일정인가요?</h3>
        <button v-for="choice in choices" :key="choice.kind" class="choice" type="button"
          :aria-labelledby="'choice-' + choice.kind" :aria-describedby="'hint-' + choice.kind" @click="emit('add', choice.kind)">
          <q-icon :name="choice.icon" size="22px" />
          <span>
            <strong :id="'choice-' + choice.kind">{{ choice.title }}</strong>
            <span :id="'hint-' + choice.kind">{{ choice.hint }}</span>
          </span>
          <q-icon name="chevron_right" size="20px" />
        </button>
        <q-btn v-if="created" flat label="나중에 정하기" @click="cancel" />
      </div>
      <p v-else-if="!row.linked" class="q-ma-none muted">
        {{ !row.active ? '미사용 업무에는 일정을 추가할 수 없습니다.' : '아직 일정이 없습니다. 등록자나 관리 담당자에게 일정 등록을 요청하세요.' }}
      </p>
      <template v-else>
        <div class="performance">
          <div v-for="metric in metrics" :key="metric.label" class="metric">
            <div>
              <strong>{{ metric.label }} {{ metric.value }}건</strong>
              <b v-if="row.target">{{ metric.rate }}</b>
            </div>
            <q-linear-progress v-if="row.target" rounded size="6px" :color="metric.color" :value="Math.min(1, metric.value / row.target)" />
            <span v-if="row.target" class="muted">{{ metric.remaining }}</span>
          </div>
          <div class="breakdown">
            <strong>미완료 {{ row.open }}건</strong>
            <span>예정 {{ row.planned }} · 진행 중 {{ row.working }}</span>
            <span :class="row.delayed ? 'text-negative' : 'muted'">미완료 중 지연 {{ row.delayed }}건</span>
          </div>
        </div>
        <div v-if="row.rules.length" class="section-heading">
          <h3>반복 규칙 <b>{{ row.rules.length }}</b></h3>
          <span v-if="row.expected != null" class="muted">연간 예상 {{ row.expected }}회</span>
          <q-space />
          <q-btn flat dense color="primary" icon-right="open_in_new" label="반복 업무 관리" to="/pm/recurring-issues" />
        </div>
        <q-markup-table v-if="row.rules.length" flat bordered dense>
          <thead><tr><th>규칙명 · 반복 일정</th><th>연간 예상</th><th>등록 / 완료 / 미완료</th><th>다음 회차</th><th v-if="row.editable">관리</th></tr></thead>
          <tbody><tr v-for="t in row.rules" :key="t.id">
            <td>
              <b>{{ t.name }}</b>
              <div class="muted">{{ !t.active ? '비활성' : t.autoEnabled ? '자동' : '수동' }} · {{ t.schedule }}</div>
              <div v-if="t.missing.length" class="text-negative">미생성 회차 · {{ t.missing.join(', ') }}</div>
            </td>
            <td data-label="연간 예상">{{ t.expected == null ? '—' : t.expected + '회' }}</td>
            <td data-label="등록 / 완료 / 미완료">{{ t.stats.total }} / {{ t.stats.done }} / {{ t.stats.open }}</td>
            <td data-label="다음 회차">
              {{ t.nextDate ?? '—' }}
              <q-btn v-if="t.nextDate && t.nextIssue" flat dense no-caps color="primary"
                :label="dDayLabel(t.nextDate, today)" @click="emit('issue', t.nextIssue)" />
              <span v-else-if="t.nextDate">{{ dDayLabel(t.nextDate, today) }} · 규칙 기준</span>
            </td>
            <td v-if="row.editable"><q-btn dense flat label="연결 해제" @click="unlink('templates', t.id, t.name)" /></td>
          </tr></tbody>
        </q-markup-table>
        <div class="section-heading"><h3>등록 스케줄 <b>{{ row.total }}</b></h3></div>
        <q-markup-table v-if="row.issues.length" flat bordered dense>
          <thead><tr><th>스케줄</th><th>담당자</th><th>시작일</th><th>마감일</th><th>상태</th><th>D-Day</th><th>연결</th></tr></thead>
          <tbody><tr v-for="issue in row.issues" :key="issue.id">
            <td><button class="issue-link" @click="emit('issue', issue)">{{ issue.key }} · {{ issue.title }}</button></td>
            <td data-label="담당자">{{ issue.assignee || '미지정' }}</td>
            <td data-label="시작일">{{ issue.start || '—' }}</td>
            <td data-label="마감일">{{ issue.due || '—' }}</td>
            <td data-label="상태"><q-badge :color="STATUS_COLOR[issue.status]">{{ STATUS_LABEL[issue.status] }}</q-badge></td>
            <td data-label="D-Day">
              <q-btn v-if="issue.due && canonicalIssueStatus(issue.status) !== 'DONE'" dense flat no-caps
                :color="(daysUntil(issue.due, today) ?? 0) < 0 ? 'negative' : 'primary'"
                :label="dDayLabel(issue.due, today)" @click="emit('issue', issue)" />
              <span v-else>—</span>
            </td>
            <td data-label="연결">
              <span v-if="issue.templateId">{{ row.rules.find(t => t.id === issue.templateId)?.name ?? '반복업무' }}</span>
              <q-btn v-else-if="row.editable" dense flat label="연결 해제" @click="unlink('issues', issue.id, issue.title)" />
              <span v-else>일회성</span>
            </td>
          </tr></tbody>
        </q-markup-table>
        <div v-else class="muted">아직 생성된 스케줄이 없습니다.</div>
      </template>
    </q-card-section>
    <q-card-actions v-if="row.linked && row.editable && row.active" align="right">
      <q-btn outline color="primary" icon="repeat" label="반복업무 연결" @click="emit('add', 'templates')" />
      <q-btn unelevated color="primary" icon="add" label="스케줄 추가" @click="emit('add', 'issues')" />
    </q-card-actions>
  </q-card>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import PmConfirmPanel from './PmConfirmPanel.vue'
import { useQuasar } from 'quasar'
import { canonicalIssueStatus, STATUS_COLOR, STATUS_LABEL } from 'src/services/pm/issue'
import { unlinkItem, type AnnualIssue, type LinkKind } from 'src/services/pm/annualWork'
import { stateColors, workLabel, type WorkRow } from 'src/utils/pm/annualWork'
import { dDayLabel, daysUntil } from 'src/utils/time/dday'
import { getErrorMessage } from 'src/utils/http/error'

const props = defineProps<{ row: WorkRow; today: number; created: boolean }>()
const emit = defineEmits<{ close: []; edit: []; add: [LinkKind]; issue: [AnnualIssue]; changed: [] }>()
const $q = useQuasar()
const choices = [
  { kind: 'issues', icon: 'event', title: '스케줄 추가', hint: '한 번만 진행할 일정을 등록합니다.' },
  { kind: 'templates', icon: 'repeat', title: '반복업무 연결', hint: '매월·매년 반복할 일정을 정합니다.' },
] as const
const metrics = computed(() => {
  const r = props.row
  const target = r.target ?? 0
  return [
    { label: '스케줄 등록', value: r.total, rate: r.registered, color: 'primary',
      remaining: target > r.total ? `등록 기준 ${target - r.total}회 남음` : '목표 횟수만큼 등록됨' },
    { label: '완료', value: r.done, rate: r.progress, color: 'positive',
      remaining: target > r.done ? `목표 달성까지 ${target - r.done}회 남음` : '연간 목표 달성' },
  ]
})
const pending = ref<{ kind: LinkKind; id: string; message: string }>()
const unlinking = ref(false)
function cancel() {
  if (unlinking.value) return
  if (pending.value) pending.value = undefined
  else emit('close')
}
function unlink(kind: LinkKind, id: string, name: string) {
  pending.value = {
    kind, id,
    message: kind === 'templates'
      ? `‘${name}’ 규칙과 해당 연도 회차를 이 업무에서 제외합니다. 원본 규칙과 스케줄은 유지됩니다.`
      : `‘${name}’은 스케줄 관리에 남습니다. 연결을 해제하면 같은 일정을 다시 연결할 수 없습니다.`,
  }
}
async function confirmUnlink() {
  if (!pending.value || unlinking.value) return
  unlinking.value = true
  try {
    await unlinkItem(props.row.id, pending.value.kind, pending.value.id)
    pending.value = undefined
    emit('changed')
  } catch (e) {
    $q.notify({ type: 'negative', message: getErrorMessage(e, '연결 해제에 실패했습니다.') })
  } finally { unlinking.value = false }
}
defineExpose({ cancel })
</script>

<style scoped>
.annual-detail {
  width: 1020px;
  max-width: 96vw;
  display: flex;
  flex-direction: column;
  color: var(--bo-text);
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.annual-detail.compact { width: 640px; }
.bo-dialog-heading, .detail-body { padding: 20px 24px; }
.bo-dialog-heading, .q-card__actions { flex: none; }
.bo-dialog-heading { max-height: 48dvh; overflow: auto; }
.bo-dialog-heading .row { gap: 8px; }
.category { color: var(--bo-muted); font-size: 13px; font-weight: 550; word-break: keep-all; }
.edit-work { color: var(--bo-secondary); font-size: 13px; }
h2, h3 { margin: 0; font-weight: 700; line-height: 1.45; letter-spacing: -0.02em; }
h2 { margin: 6px 0 12px; font-size: 21px; }
h3 { font-size: 15px; }
h3 b { margin-left: 4px; color: var(--bo-accent-ink); }
.meta, .section-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.meta { column-gap: 20px; font-size: 13px; color: var(--bo-muted); }
.meta .q-icon { font-size: 17px; }
.meta b { margin-left: 4px; color: var(--bo-text); }
.detail-body { min-height: 0; }
.description { margin: 0 0 20px; color: var(--bo-secondary); line-height: 1.65; white-space: pre-wrap; }
.muted { color: var(--bo-muted); font-size: 12px; }
.saved { color: var(--bo-success); font-size: 13px; font-weight: 600; }
.choices { display: grid; gap: 10px; }
.choice {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  background: var(--bo-surface);
  border: 1px solid var(--bo-border-strong);
  border-radius: var(--bo-control-radius);
  color: var(--bo-muted);
  font: inherit;
  text-align: left;
  cursor: pointer;
  word-break: keep-all;
}
.choice:hover, .choice:focus-visible { background: var(--bo-accent-soft); border-color: var(--q-primary); }
.choice .q-icon:first-child { color: var(--bo-accent-ink); }
.choice strong { display: block; color: var(--bo-text); font-size: 15px; }
.choice span span { display: block; margin-top: 3px; font-size: 13px; }
.choices .q-btn { justify-self: center; color: var(--bo-secondary); }
.performance { background: var(--bo-surface-subtle); border-radius: var(--bo-control-radius); }
.annual-detail :deep(.q-btn .q-icon) { font-size: 18px; }
.performance { display: grid; grid-template-columns: repeat(3, 1fr); padding: 18px 20px; gap: 28px; }
.metric, .breakdown { display: grid; gap: 6px; align-content: center; font-size: 13px; }
.performance strong { font-size: 14px; }
.metric > div:first-child { display: flex; justify-content: space-between; gap: 4px; flex-wrap: wrap; }
.breakdown { border-left: 1px solid var(--bo-border); padding-left: 24px; }
.section-heading { margin: 24px 0 10px; }
th, td { text-align: left; }
.annual-detail td { height: 48px; }
td:first-child, td:nth-child(2), td:last-child { white-space: normal; max-width: 170px; }
td:first-child { max-width: 315px; }
.issue-link { font: inherit; text-align: left; color: var(--q-primary); border: 0; background: none; cursor: pointer; padding: 8px 0; overflow-wrap: anywhere; }
.issue-link:hover { text-decoration: underline; }
body.body--dark .annual-detail { --q-negative: #fda29b; }
body.body--dark .issue-link,
body.body--dark .annual-detail :deep(.text-primary) { color: var(--bo-accent-ink) !important; }
.annual-detail .q-card__actions { padding: 16px 24px; gap: 8px; border-top: 1px solid var(--bo-border); }
.q-card__actions .q-btn { margin: 0; }
@media (max-width: 820px) {
  .performance { padding: 12px; grid-template-columns: 1fr 1fr; gap: 16px; }
  .breakdown { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 6px 12px; border: 0; padding: 0; align-items: baseline; }
  .detail-body :deep(table), tbody { display: block; }
  thead { display: none; }
  .annual-detail tbody tr { display: grid; height: auto; gap: 8px; padding: 12px; }
  tr + tr { border-top: 1px solid var(--bo-border); }
  .annual-detail tbody tr td { display: flex; align-items: center; gap: 4px; height: auto; border: none; max-width: none; padding: 0; white-space: normal; }
  .annual-detail tbody tr td:first-child { display: block; padding-left: 0; }
  .annual-detail tbody tr td[data-label]::before { content: attr(data-label); background: transparent; position: static; width: auto; flex: none; margin-right: auto; color: var(--bo-muted); }
  td:last-child { justify-content: end; }
  .issue-link { padding: 0; }
}
@media (max-width: 560px) {
  .bo-dialog-heading, .detail-body { padding: 16px; }
  h2 { font-size: 18px; }
  .meta { column-gap: 12px; }
  .choice { padding: 12px; gap: 10px; }
  .annual-detail .q-card__actions { display: grid; grid-template-columns: 1fr 1fr; padding: 12px 16px; }
  .annual-detail .q-card__actions .q-btn { padding-inline: 4px; min-height: 44px; font-size: 13px; }
}
@media (max-height: 500px) {
  .annual-detail { display: block; scroll-padding-bottom: 72px; }
  .bo-dialog-heading { max-height: none; }
  .annual-detail .q-card__actions {
    position: sticky;
    bottom: 0;
    z-index: 1;
    background: var(--bo-surface);
    padding-block: 10px;
  }
}
</style>
