import { marked } from 'marked'
import type { Issue } from '../../services/pm/issue'

// 이슈 번호(#123), URL 조각, 마크다운 제목(# 제목)은 태그가 아니다.
const hashtag = /(?:^|[\s([{"'“‘,，、])#([\p{L}\p{N}][\p{L}\p{N}\p{M}]*(?:[-_][\p{L}\p{N}\p{M}]+)*)/gu

export function extractIssueTags(description?: string | null): string[] {
  if (!description?.includes('#')) return []
  // Toast UI가 WYSIWYG에서 이스케이프한 문자도 표시되는 본문과 같이 읽는다.
  const text = description.normalize('NFC').replace(/\\([#_-])/g, '$1')
  const tags = new Map<string, string>()
  try {
    marked.walkTokens(marked.lexer(text), collect)
  } catch {
    // 본문 하나의 마크다운 파싱 오류가 전체 이슈 조회를 막지 않게 한다.
    return []
  }
  return [...tags.values()]

  function collect(token: marked.Token) {
    // 링크의 표시 문구와 목적지, 이미지, 코드 블록 등은 제외한다.
    if (token.type === 'link') token.tokens = []
    if (token.type !== 'text' || ('tokens' in token && token.tokens)) return
    for (const [, name] of token.raw.matchAll(hashtag)) {
      if (!name || !/\p{L}/u.test(name)) continue
      const key = name.toLowerCase()
      if (!tags.has(key)) tags.set(key, name)
    }
  }
}

export function indexIssueTags(issues: Pick<Issue, 'id' | 'description'>[]) {
  const byIssue = new Map<string, string[]>()
  const counts = new Map<string, { name: string; count: number }>()
  for (const issue of issues) {
    const tags = extractIssueTags(issue.description)
    byIssue.set(issue.id, tags)
    for (const name of tags) {
      const key = name.toLowerCase()
      const group = counts.get(key)
      if (group) group.count++
      else counts.set(key, { name, count: 1 })
    }
  }
  const groups = [...counts.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, 'ko'))
  return { byIssue, groups }
}

export function tagLocation(projectId: string, tag: string) {
  return { path: '/pm/projects/' + encodeURIComponent(projectId) + '/backlog', query: { tag } }
}
