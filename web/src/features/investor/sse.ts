import { apiFetch, parseApiError } from '@/api/client'

import type { AskResponse } from '@/features/investor/types'

export type StreamTool = {
  id: string
  name: string
  status?: string
  at?: string
  detail?: string
}

export function formatToolTime(date = new Date()): string {
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

export type StreamProgress = {
  draft: string
  done: AskResponse | null
  failed: AskResponse | null
  tools: StreamTool[]
}

export type SseAskHandlers = {
  onDraftDelta?: (chunk: string) => void
  onDraftClear?: () => void
  onToolStart?: (tool: StreamTool) => void
  onToolResult?: (tool: StreamTool) => void
}

function parseSseBlock(block: string): { event: string; data: string } | null {
  if (!block.trim() || block.trimStart().startsWith(':')) {
    return null
  }
  let event = 'message'
  let data = ''
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) {
      event = line.slice(6).trim()
    } else if (line.startsWith('data:')) {
      data = line.slice(5).trim()
    }
  }
  if (!data) {
    return null
  }
  return { event, data }
}

/** Thin consumer for gateway SSE (`draft_*`, `done`, `error`). */
export async function consumeSseAsk(
  path: string,
  body: object,
  signal?: AbortSignal,
  handlers?: SseAskHandlers,
): Promise<StreamProgress> {
  const response = await apiFetch(path, {
    method: 'POST',
    body: JSON.stringify(body),
    signal,
  })
  if (!response.ok) {
    throw await parseApiError(response)
  }
  const reader = response.body?.getReader()
  if (!reader) {
    throw new Error('No response body')
  }

  const decoder = new TextDecoder()
  let buffer = ''
  let draft = ''
  let done: AskResponse | null = null
  let failed: AskResponse | null = null
  const tools: StreamTool[] = []

  while (true) {
    const { value, done: streamDone } = await reader.read()
    if (streamDone) {
      break
    }
    buffer += decoder.decode(value, { stream: true })
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop() ?? ''
    for (const block of blocks) {
      const parsed = parseSseBlock(block)
      if (!parsed) {
        continue
      }
      const payload = JSON.parse(parsed.data) as Record<string, unknown>
      if (parsed.event === 'draft_delta' && typeof payload.text === 'string') {
        draft += payload.text
        handlers?.onDraftDelta?.(payload.text)
      } else if (parsed.event === 'draft_clear') {
        draft = ''
        handlers?.onDraftClear?.()
      } else if (parsed.event === 'tool_start' || parsed.event === 'tool_result') {
        const id = String(payload.id ?? tools.length)
        const previous = tools.find((row) => row.id === id)
        const tool: StreamTool = {
          id,
          name: String(payload.name ?? previous?.name ?? ''),
          status:
            typeof payload.status === 'string' ? payload.status : previous?.status,
          at: previous?.at ?? formatToolTime(),
          detail:
            typeof payload.detail === 'string'
              ? payload.detail
              : previous?.detail,
        }
        const existing = tools.findIndex((row) => row.id === id)
        if (existing >= 0) tools[existing] = tool
        else tools.push(tool)
        if (parsed.event === 'tool_start') handlers?.onToolStart?.(tool)
        else handlers?.onToolResult?.(tool)
      } else if (parsed.event === 'done') {
        done = {
          stop: String(payload.stop ?? ''),
          answer:
            payload.answer === null || payload.answer === undefined
              ? null
              : String(payload.answer),
          unverified: payload.unverified === true,
          cached: payload.cached === true,
        }
      } else if (parsed.event === 'error') {
        failed = {
          stop: String(payload.stop ?? 'error'),
          answer:
            payload.answer === null || payload.answer === undefined
              ? null
              : String(payload.answer),
        }
      }
    }
  }

  return { draft, done, failed, tools }
}