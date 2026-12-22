import { api } from 'src/boot/axios';
import type { SRStatus } from './sr';

export const deploymentPath = '/pm/sr/deployments';
export const stages = {
  DRAFT: '편성 중',
  PLANNED: '계획 확정',
  REVIEW: '결과 작성',
  CLOSED: '결과 확정',
  CANCELLED: '취소',
};
export const outcomes = {
  SUCCESS: '성공',
  FAILED: '실패',
  ROLLBACK: '원복',
  MOVED: '이월',
  SKIPPED: '미실시',
};
export type Kind = 'PLAN' | 'RESULT';
export const workLabels = { PLAN: '작업계획서', RESULT: '작업결과서' };
export type Outcome = keyof typeof outcomes;
export const labels = { PLAN: '배포계획서', RESULT: '배포결과서' };
export interface Candidate {
  srId: string;
  srNo: string;
  title: string;
  system: string;
  requesterName: string;
  assignee: string;
  assigneeId: string;
  status: SRStatus;
  desired: string;
  blocked?: string;
}
export interface Actual {
  outcome: Outcome;
  at: string;
  note: string;
  recovery: string;
  followup: string;
  owner: string;
  due: string;
}
export interface Target extends Candidate {
  statusReadOnly?: boolean;
  scheduled: string;
  result: Actual | null;
  documentNote: string;
  removed?: boolean;
  incoming?: boolean;
  fromRound?: string;
  to?: string;
  moving?: string;
  moveReason?: string;
  preMove?: boolean;
  applied: boolean;
  completed: boolean;
  error: string;
  processing?: { actor: string; complete: boolean; pm: boolean };
  addedReason?: string;
}
export interface Work {
  id: string;
  title: string;
  templateTitle: string;
  version: number;
  workDate: string;
  assets: string[];
}
export interface WorkLink extends Work {
  srIds: string[];
  reportData?: { beforeImages?: string[]; afterImages?: string[] };
  kind: Kind;
  planId: string;
  planPairs?: { srId: string; planId: string }[];
  current?: Work | null;
  unavailable?: boolean;
}
export function matchingPlan(link: WorkLink, srId: string) {
  return link.planPairs?.find((p) => p.srId === srId)?.planId || link.planId;
}
export interface Edition {
  kind: Kind;
  edition: number;
  final: boolean;
}
export interface Times {
  start: string;
  end: string;
  baseline: number;
}
export interface Snapshot extends Times {
  leadName?: string;
  items: Target[];
  links: WorkLink[];
}
export type ReportPart = string | { key: string; fallback?: string; prefix?: string };
export type ReportBlock =
  | {
      type: 'title' | 'heading' | 'attachment' | 'byline' | 'label' | 'purpose' | 'note' | 'stamp';
      text: string;
      parts?: ReportPart[];
      targets?: boolean;
      schedule?: boolean;
    }
  | {
      type: 'table';
      style: string;
      widths: number[];
      rows: string[][];
      edits?: Record<number, Record<number, ReportPart[]>>;
      markdown?: Record<
        number,
        Record<
          number,
          {
            text: string;
            prefix?: string;
            suffix?: string;
            field?: 'detail' | 'before' | 'after';
          }[]
        >
      >;
      merges: [number, number, number, number][];
      images?: Record<number, Record<number, string[]>>;
    };
export interface Report extends Edition {
  notes: Record<string, string>;
  excludedImages?: Record<string, string[]>;
  workerIds?: Record<string, string[]>;
  snapshot: Snapshot;
  confirmed: string;
  author: string;
  reason: string;
  stale?: boolean;
  pages: ReportBlock[][];
  defaults: Record<string, string>[];
  systems?: { scope: string; srIds: string[]; defaults: Record<string, string> }[];
  categoryRules?: [string, string][];
  filename: string;
}
export interface Round extends Times {
  id: string;
  deploymentDate: string;
  actualStart: string;
  actualEnd: string;
  planLead: string;
  leadId: string;
  leadName: string;
  phase: keyof typeof stages;
  version: number;
  count: number;
  month: string;
  number: number;
  reports: Edition[];
}
export interface DeploymentEvent {
  at: string;
  actor: string;
  actorId?: string;
  action: string;
  detail: string;
  changes?: string[];
}
export interface Detail extends Round {
  items: Target[];
  statusTargets?: SRStatus[];
  links: WorkLink[];
  canControl: boolean;
  canRecordResults: boolean;
  completionCount: number;
  completionPending: number;
  reports: Report[];
  history: DeploymentEvent[];
}
export type Save = (
  path: string,
  data: Record<string, unknown>,
  method?: 'post' | 'put',
) => Promise<boolean>;
export const localTime = (s?: string) => s?.slice(0, 16) || '';
export const displayTime = (s?: string) => localTime(s).replace('T', ' ') || '미정';
export const timeSpan = (start: string, end: string) => start && end
  ? start.slice(11, 16) + ' – ' + (start.slice(0, 10) === end.slice(0, 10) ? '' : '다음 날 ') + end.slice(11, 16)
  : '시간 미정';
export const nowKst = () => new Date(Date.now() + 9 * 3600000).toISOString().slice(0, 16);
export const roundName = (id: string) =>
  id && id.slice(0, 4) + '년 ' + Number(id.slice(5, 7)) + '월 ' + id.slice(-1) + '차';
export const visibleTargets = (r: Detail) =>
  r.items.filter((i) => !i.removed && !i.incoming && !i.preMove);
export const srDeploymentApi = '/sr-deployments';
export async function listRounds() {
  return (await api.get<Round[]>(srDeploymentApi)).data;
}
export function deploymentError(e: unknown) {
  const msg = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof msg === 'string'
    ? msg
    : Array.isArray(msg)
      ? '입력값을 확인해 주세요.'
      : '요청을 처리하지 못했습니다. 최신 자료를 확인해 주세요.';
}
export function documentLabel(r: Round, kind: Kind) {
  const doc = r.reports.filter((d) => d.kind === kind).at(-1);
  return doc ? (doc.final ? '확정 ' : '초안 ') + doc.edition + '판' : '작성 전';
}
