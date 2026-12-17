export type PendingTool = {
  name?: string
  args?: Record<string, unknown>
}

export type JobSource = {
  id?: string
  kind: string
  locator: string
  viewable?: boolean
}

export type JobView = {
  id: string
  kind: string
  status?: string
  created?: string | null
  finished?: string | null
  processed?: number
  total?: number
  result?: unknown
  error?: string | null
  pending_tool?: PendingTool | null
  source?: JobSource | null
}

export function jobAnswers(result: unknown): string[] {
  if (!Array.isArray(result)) return []
  return result.flatMap((item) => {
    if (!item || typeof item !== 'object') return []
    const answer = (item as { answer?: unknown }).answer
    return typeof answer === 'string' && answer ? [answer] : []
  })
}

export function terminalStatus(status: string | undefined): boolean {
  return status === 'done' || status === 'error'
}

export function alreadyStored(result: unknown): boolean {
  if (!result || typeof result !== 'object' || Array.isArray(result)) return false
  return (result as { already_stored?: unknown }).already_stored === true
}

export function storedListingIds(result: unknown): string[] {
  if (!alreadyStored(result)) return []
  const ids = (result as { listing_ids?: unknown }).listing_ids
  if (!Array.isArray(ids)) return []
  return ids.filter((id): id is string => typeof id === 'string' && id !== '')
}
