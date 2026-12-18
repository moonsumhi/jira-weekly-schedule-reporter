import { computed, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { AxiosError } from 'axios'
import { Notify } from 'quasar'
import { getIssue, type Issue } from 'src/services/pm/issue'

/** The project page owns one history entry for the entire issue drill-down. */
export function useProjectIssueDialog(reload: () => Promise<void>) {
  const route = useRoute()
  const router = useRouter()
  const detailIssue = shallowRef<Issue | null>(null)
  const commentId = computed(() => typeof route.query.commentId === 'string' ? route.query.commentId : null)
  let pendingIssue: Issue | null = null

  function locationFor(issueId?: string) {
    const query = { ...route.query }
    delete query.commentId
    if (issueId) query.issueId = issueId
    else delete query.issueId
    return { path: route.path, query, hash: route.hash }
  }

  function openDetail(issue: Issue | string) {
    pendingIssue = typeof issue === 'string' ? null : issue
    void router.push(locationFor(typeof issue === 'string' ? issue : issue.id))
  }

  function navigateDetail(issue: Issue) {
    pendingIssue = issue
    void router.replace(locationFor(issue.id))
  }

  function closeDetail() {
    const page = locationFor()
    // A link opened in a new tab has no underlying list entry to go back to.
    if (router.options.history.state.back === router.resolve(page).fullPath) router.back()
    else void router.replace(page)
  }

  watch([() => route.params.projectId, () => route.query.issueId], async ([projectId, id], _, onCleanup) => {
    const selected = pendingIssue
    pendingIssue = null
    const previous = detailIssue.value
    if (typeof projectId !== 'string' || id === undefined) {
      detailIssue.value = null
      if (previous && previous.projectId === projectId) void reload()
      return
    }
    if (selected && selected.id === id && selected.projectId === projectId) {
      detailIssue.value = selected
      return
    }

    // Shared links and Forward must work even outside saved filters or the active sprint.
    detailIssue.value = null
    let stale = false
    onCleanup(() => { stale = true })
    let message = '이슈를 찾을 수 없거나 조회 권한이 없습니다.'
    if (typeof id === 'string' && /^[\w-]+$/.test(id)) {
      try {
        const issue = await getIssue(projectId, id)
        if (stale) return
        if (issue.id === id && issue.projectId === projectId) {
          detailIssue.value = issue
          return
        }
      } catch (error) {
        const status = (error as AxiosError).response?.status
        if (stale || status === 401) return
        if (!status || status >= 500) message = '이슈를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.'
      }
    }
    Notify.create({ type: 'warning', message })
    void router.replace(locationFor())
  }, { immediate: true })

  return { detailIssue, commentId, openDetail, navigateDetail, closeDetail }
}
