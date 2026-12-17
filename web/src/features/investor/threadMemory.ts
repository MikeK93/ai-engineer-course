const KEY = 'listing-desk.threads'

function readMap(): Record<string, string> {
  try {
    const raw = sessionStorage.getItem(KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    if (!parsed || typeof parsed !== 'object') return {}
    const out: Record<string, string> = {}
    for (const [id, listingId] of Object.entries(parsed)) {
      if (typeof listingId === 'string' && listingId) out[id] = listingId
    }
    return out
  } catch {
    return {}
  }
}

export function rememberThread(sessionId: string, listingId: string) {
  const map = readMap()
  map[sessionId] = listingId
  sessionStorage.setItem(KEY, JSON.stringify(map))
}

export function listingForSession(sessionId: string): string | undefined {
  return readMap()[sessionId]
}
