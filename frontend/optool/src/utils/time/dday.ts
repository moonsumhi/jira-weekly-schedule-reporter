const DAY_MS = 24 * 60 * 60 * 1000

export function dateStringDayKey(dateStr: string): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(dateStr.trim())
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const key = Date.UTC(year, month - 1, day)
  const parsed = new Date(key)
  if (parsed.getUTCFullYear() !== year || parsed.getUTCMonth() !== month - 1 || parsed.getUTCDate() !== day) return null
  return key
}

export function daysUntil(dateStr: string, today: number): number | null {
  const targetDay = dateStringDayKey(dateStr)
  return targetDay === null ? null : Math.trunc((targetDay - today) / DAY_MS)
}

export function dDayLabel(dateStr: string, today: number): string {
  const diff = daysUntil(dateStr, today)
  if (diff === null) return ''
  if (diff === 0) return 'D-Day'
  if (diff > 0) return `D-${diff}`
  return `D+${Math.abs(diff)}`
}
