import type { TranscriptTool } from '@/components/desk/StreamTranscript'

const KEY = 'listing-desk.turn-tools'

type Store = Record<string, TranscriptTool[][]>

function readStore(): Store {
  try {
    const raw = sessionStorage.getItem(KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    if (!parsed || typeof parsed !== 'object') return {}
    return parsed as Store
  } catch {
    return {}
  }
}

function writeStore(store: Store) {
  sessionStorage.setItem(KEY, JSON.stringify(store))
}

export function rememberTurnTools(
  sessionId: string,
  turnIndex: number,
  tools: TranscriptTool[],
) {
  if (!sessionId || tools.length === 0) return
  const store = readStore()
  const turns = [...(store[sessionId] ?? [])]
  while (turns.length <= turnIndex) turns.push([])
  turns[turnIndex] = tools
  store[sessionId] = turns
  writeStore(store)
}

export function toolsForSession(sessionId: string): TranscriptTool[][] {
  return readStore()[sessionId] ?? []
}

export function nextAssistantTurnIndex(messages: { role: string }[]): number {
  return messages.filter((row) => !/user|investor|human/i.test(row.role)).length
}

export function forgetSessionTools(sessionId: string) {
  const store = readStore()
  if (!store[sessionId]) return
  delete store[sessionId]
  writeStore(store)
}