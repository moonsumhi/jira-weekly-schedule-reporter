import type {
  ReportSnapshot,
  ResourceMetric,
  ResourceServer,
} from 'src/services/inspectionReports';

import { actionStates, actionStatus, inspectionActionNote } from './inspectionResources';

export { inspectionActionNote };

const metricKinds = ['cpu', 'ram', 'disk'] as const;
const metricLabels = { cpu: 'CPU', ram: 'RAM', disk: '디스크' };

export function resourceReview(snapshot: Pick<ReportSnapshot, 'servers' | 'thresholds'>) {
  return snapshot.servers
    .map((server) => ({
      server,
      // Usage warnings are already shown with their measurements, using saved thresholds.
      findings: server.findings.filter(
        (finding) => !/^(CPU|RAM|디스크)\s+[\d.]+%$/.test(finding.label.trim()),
      ),
      pendingAction:
        (server.action && server.action.isResolved !== true) ||
        (!server.action && !!inspectionActionNote(server.actionItems)),
      metrics: metricKinds
        .filter((kind) => {
          const value = server[kind].value;
          return value == null || value >= snapshot.thresholds.warning;
        })
        .map((kind) => ({
          kind,
          label: metricLabels[kind],
          metric: server[kind],
          level: resourceMetricLevel(server[kind].value, snapshot.thresholds),
        })),
    }))
    .filter((row) => row.metrics.length || row.findings.length || row.pendingAction)
    .sort(
      (a, b) =>
        resourcePriority(a.server, snapshot.thresholds, a.findings) -
        resourcePriority(b.server, snapshot.thresholds, b.findings),
    );
}

// A completed action can outlive the finding. The full snapshot is authoritative
// even when the measurement table is collapsed or the appendix is disabled.
export function reportActionRows(servers: ResourceServer[], review: ReturnType<typeof resourceReview>) {
  const byKey = new Map(review.map((row) => [row.server.key, row]));
  return servers
    .flatMap((server) => {
      const row = byKey.get(server.key);
      const status = actionStatus(server, !!row);
      if (!status) return [];
      const note = inspectionActionNote(server.actionItems);
      const reasons = note
        ? [note]
        : [
            ...(row?.metrics.map(({ label, metric }) =>
              metric.value == null ? `${label} 측정값 없음` : `${label} ${metric.value}%`,
            ) || []),
            ...(row?.findings.map((item) => item.label) || []),
          ];
      return [{ server, actionStatus: status, reasons }];
    })
    .sort((a, b) => actionStates[a.actionStatus].rank - actionStates[b.actionStatus].rank);
}

export function resourceMetricLevel(
  value: ResourceMetric['value'],
  thresholds: ReportSnapshot['thresholds'],
) {
  return value == null
    ? 'missing'
    : value >= thresholds.danger
      ? 'danger'
      : value >= thresholds.warning
        ? 'warning'
        : 'neutral';
}

function resourcePriority(
  server: ResourceServer,
  thresholds: ReportSnapshot['thresholds'],
  findings: ResourceServer['findings'],
) {
  const ranks = { danger: 0, warning: 1, missing: 2, neutral: 3 };
  return Math.min(
    ...metricKinds.map((kind) => ranks[resourceMetricLevel(server[kind].value, thresholds)]),
    ...findings.map((finding) => (finding.level === 'danger' ? ranks.danger : ranks.warning)),
  );
}
