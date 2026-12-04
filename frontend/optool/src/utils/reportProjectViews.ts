import type { ProjectBreakdown } from 'src/services/pm/reports'

export type ReportProjectView = 'all' | 'mine' | 'favorites'

export function parseReportProjectView(value: string | null): ReportProjectView {
  return value === 'mine' || value === 'favorites' ? value : 'all'
}

/** Select whole projects from this report, retaining teammates' work and report order. */
export function getReportProjectViews(
  projects: ProjectBreakdown[],
  userId: string | number | null | undefined,
  favoriteIds: readonly string[],
): Record<ReportProjectView, ProjectBreakdown[]> {
  const favorites = new Set(favoriteIds)
  const mine = userId == null ? [] : projects.filter(project =>
    [project.completed, project.inProgress, project.delayed, project.upcoming].some(items =>
      items.some(item => item.assigneeId != null && String(item.assigneeId) === String(userId)),
    ),
  )
  return {
    all: projects,
    mine,
    favorites: projects.filter(project => favorites.has(project.projectId)),
  }
}
