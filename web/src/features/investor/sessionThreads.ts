import type { InvestorSession } from '@/features/investor/types'
import { listingForSession } from '@/features/investor/threadMemory'

export const NEW_SESSION_LABEL = 'New session'

export type SessionTimeGroup = 'today' | 'yesterday' | 'week' | 'older'

const GROUP_LABELS: Record<SessionTimeGroup, string> = {
  today: 'Today',
  yesterday: 'Yesterday',
  week: 'This week',
  older: 'Older',
}

export function listingIdForRow(row: InvestorSession): string | undefined {
  return row.listing_id || listingForSession(row.session_id)
}

export function labelForSession(row: InvestorSession): string {
  if (row.name?.trim()) return row.name.trim()
  return NEW_SESSION_LABEL
}

export function listingHintForSession(row: InvestorSession): string | undefined {
  const hint = row.listing_label?.trim()
  if (hint) return hint
  if (listingIdForRow(row)) return 'Listing'
  return undefined
}

/** Every owned thread is one sidebar row. */
export function sidebarSessions(sessions: InvestorSession[]): InvestorSession[] {
  return sessions
}

export function pickDefaultSession(
  sessions: InvestorSession[],
): InvestorSession | undefined {
  return sidebarSessions(sessions)[0]
}

export function findByListingId(
  sessions: InvestorSession[],
  listingId: string,
): InvestorSession | undefined {
  return sidebarSessions(sessions).find(
    (row) => listingIdForRow(row) === listingId,
  )
}

export function findBySessionId(
  sessions: InvestorSession[],
  sessionId: string,
): InvestorSession | undefined {
  return sidebarSessions(sessions).find((row) => row.session_id === sessionId)
}

function startOfDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
}

export function timeGroupForActivity(activityAt?: string): SessionTimeGroup {
  if (!activityAt) return 'older'
  const when = new Date(activityAt)
  if (Number.isNaN(when.getTime())) return 'older'
  const now = new Date()
  const day = startOfDay(when)
  const today = startOfDay(now)
  const diffDays = Math.floor((today - day) / 86_400_000)
  if (diffDays === 0) return 'today'
  if (diffDays === 1) return 'yesterday'
  if (diffDays < 7) return 'week'
  return 'older'
}

export function groupSessions(
  sessions: InvestorSession[],
): { key: SessionTimeGroup; label: string; rows: InvestorSession[] }[] {
  const order: SessionTimeGroup[] = ['today', 'yesterday', 'week', 'older']
  const buckets = new Map<SessionTimeGroup, InvestorSession[]>()
  for (const row of sessions) {
    const key = timeGroupForActivity(row.activity_at)
    const list = buckets.get(key) ?? []
    list.push(row)
    buckets.set(key, list)
  }
  return order
    .filter((key) => (buckets.get(key)?.length ?? 0) > 0)
    .map((key) => ({
      key,
      label: GROUP_LABELS[key],
      rows: buckets.get(key) ?? [],
    }))
}

export function formatSessionRowTime(activityAt?: string): string {
  if (!activityAt) return ''
  const when = new Date(activityAt)
  if (Number.isNaN(when.getTime())) return ''
  const now = new Date()
  const group = timeGroupForActivity(activityAt)
  const time = when.toLocaleTimeString(undefined, {
    hour: 'numeric',
    minute: '2-digit',
  })
  if (group === 'today') return time
  if (group === 'yesterday') return time
  if (group === 'week') {
    return `${when.toLocaleDateString(undefined, { weekday: 'short' })} ${time}`
  }
  return when.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}