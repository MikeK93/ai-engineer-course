import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { ErrorState } from '@/components/desk/ErrorState'
import { TranscriptSkeleton } from '@/components/desk/pageSkeletons'
import { StreamTranscript } from '@/components/desk/StreamTranscript'
import type { TranscriptTool } from '@/components/desk/StreamTranscript'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@/components/ui/form'
import { humanizeError } from '@/features/auth/access'
import { getSessionCard, getSessionMessages } from '@/features/investor/api'
import { ConfirmCard } from '@/features/investor/ConfirmCard'
import { investorKeys } from '@/features/investor/queries'
import { formatMessageClock } from '@/features/investor/messageTime'
import { consumeSseAsk } from '@/features/investor/sse'
import type { ThreadMessage } from '@/features/investor/types'
import { SESSIONS_TRANSCRIPT_SCROLLER_CLASS } from '@/features/investor/sessionsLayout'
import {
  nextAssistantTurnIndex,
  rememberTurnTools,
  toolsForSession,
} from '@/features/investor/turnToolsMemory'
import { cn } from '@/lib/utils'

const threadSchema = z.object({
  question: z.string().min(1, 'Question is required'),
})

type ThreadValues = z.infer<typeof threadSchema>

function serverTools(message: ThreadMessage, turn: number): TranscriptTool[] {
  return (message.tools ?? []).map((tool, index) => ({
    id: tool.id ?? `${tool.name}-${turn}-${index}`,
    name: tool.name,
    status: tool.status,
    at: tool.at ? formatMessageClock(tool.at) || tool.at : undefined,
  }))
}

type SessionThreadChatProps = {
  sessionId: string | undefined
  listingId?: string
  title?: string
  catalogHint?: string
  placeholder: string
  submitLabel: string
  streamingLabel: string
  seededQuestion?: string
  onSeedConsumed?: () => void
  waitingFromServer?: boolean
  sessionTool?: string
  sessionArguments?: Record<string, unknown>
  historyPending?: boolean
  threadError?: unknown
}

export function SessionThreadChat({
  sessionId,
  listingId,
  title,
  catalogHint,
  placeholder,
  submitLabel,
  streamingLabel,
  seededQuestion = '',
  onSeedConsumed,
  waitingFromServer = false,
  sessionTool,
  sessionArguments,
  historyPending = false,
  threadError,
}: SessionThreadChatProps) {
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState('')
  const [tools, setTools] = useState<TranscriptTool[]>([])
  const [terminalStop, setTerminalStop] = useState<string | null>(null)
  const [terminalAnswer, setTerminalAnswer] = useState<string | null>(null)
  const [unverified, setUnverified] = useState(false)
  const [cached, setCached] = useState(false)
  const [streamError, setStreamError] = useState<string | null>(null)
  const [streaming, setStreaming] = useState(false)
  const [awaiting, setAwaiting] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [toolsRevision, setToolsRevision] = useState(0)
  const seededOnce = useRef(false)
  const lastQuestion = useRef('')
  const sawStream = useRef(false)
  const transcriptRef = useRef<HTMLDivElement>(null)

  const history = useQuery({
    queryKey: ['investor', 'messages', sessionId],
    queryFn: () => getSessionMessages(sessionId ?? ''),
    enabled: Boolean(sessionId),
  })
  const card = useQuery({
    queryKey: ['investor', 'card', sessionId],
    queryFn: () => getSessionCard(sessionId ?? ''),
    enabled: Boolean(sessionId),
  })

  useEffect(() => {
    setDraft('')
    setTools([])
    setTerminalStop(null)
    setTerminalAnswer(null)
    setUnverified(false)
    setCached(false)
    setStreamError(null)
    setShowConfirm(false)
    setAwaiting(false)
    seededOnce.current = false
  }, [sessionId])

  const form = useForm<ThreadValues>({
    resolver: zodResolver(threadSchema),
    defaultValues: { question: seededQuestion },
  })

  useEffect(() => {
    if (!seededQuestion || seededOnce.current) return
    seededOnce.current = true
    form.setValue('question', seededQuestion)
  }, [seededQuestion, form])

  const stored = history.data?.messages ?? []

  useEffect(() => {
    if (!terminalAnswer) return
    const last = stored[stored.length - 1]
    if (last?.content === terminalAnswer) {
      setTerminalStop(null)
      setTerminalAnswer(null)
      setUnverified(false)
      setCached(false)
      setTools([])
    }
  }, [stored, terminalAnswer])
  const last = stored[stored.length - 1]
  const echoed = terminalAnswer != null && last?.content === terminalAnswer
  const messages = echoed ? stored.slice(0, -1) : stored

  const toolsByAssistantTurn = useMemo(() => {
    void toolsRevision
    const memory = sessionId ? toolsForSession(sessionId) : []
    const turns: TranscriptTool[][] = []
    for (const message of stored) {
      if (/user|investor|human/i.test(message.role)) continue
      const fromServer = serverTools(message, turns.length)
      turns.push(fromServer.length > 0 ? fromServer : (memory[turns.length] ?? []))
    }
    return turns
  }, [stored, sessionId, toolsRevision])

  const cardTool = card.data?.tool ?? sessionTool
  const cardArgs = card.data?.arguments ?? sessionArguments
  const showCard =
    Boolean(sessionId) &&
    (card.data != null || waitingFromServer || showConfirm)

  const showLiveAnswer =
    terminalStop !== 'confirm' && Boolean(terminalStop || terminalAnswer)

  useEffect(() => {
    if (!showCard) return
    const node = transcriptRef.current
    if (!node) return
    node.scrollTop = node.scrollHeight
  }, [showCard, sessionId, stored.length, card.data])

  const retryAsk = async (question: string) => {
    if (!sessionId || streaming || !question.trim()) return
    const turnIndex = nextAssistantTurnIndex(stored)
    setStreaming(true)
    setStreamError(null)
    setDraft('')
    setTools([])
    setTerminalStop(null)
    setTerminalAnswer(null)
    setUnverified(false)
    setCached(false)
    sawStream.current = false
    setAwaiting(true)
    void queryClient.invalidateQueries({ queryKey: ['investor', 'messages', sessionId] })
    const noteStream = () => {
      if (sawStream.current) return
      sawStream.current = true
      setAwaiting(false)
    }
    try {
      const result = await consumeSseAsk(
        `/sessions/${encodeURIComponent(sessionId)}/ask`,
        { question },
        undefined,
        {
          onDraftDelta: (chunk) => {
            noteStream()
            setDraft((prev) => prev + chunk)
          },
          onDraftClear: () => setDraft(''),
          onToolStart: (tool) => {
            noteStream()
            setTools((prev) => [...prev.filter((row) => row.id !== tool.id), tool])
          },
          onToolResult: (tool) =>
            setTools((prev) => [...prev.filter((row) => row.id !== tool.id), tool]),
        },
      )
      const terminal = result.done ?? result.failed
      const finishedTools = result.tools ?? []
      if (finishedTools.length > 0) {
        rememberTurnTools(sessionId, turnIndex, finishedTools)
        setToolsRevision((value) => value + 1)
        setTools(finishedTools)
      } else {
        setTools([])
      }
      setDraft('')
      setTerminalStop(terminal?.stop ?? null)
      setTerminalAnswer(terminal?.answer ?? null)
      setUnverified(terminal?.unverified === true)
      setCached(terminal?.cached === true)
      if (terminal?.stop === 'confirm' && listingId) {
        setShowConfirm(true)
        void queryClient.invalidateQueries({ queryKey: investorKeys.sessions })
        void queryClient.invalidateQueries({ queryKey: ['investor', 'card', sessionId] })
      }
      await queryClient.invalidateQueries({
        queryKey: ['investor', 'messages', sessionId],
      })
    } catch (caught) {
      setStreamError(humanizeError(caught))
    } finally {
      setAwaiting(false)
      setStreaming(false)
    }
  }
  const showHeader = Boolean(title?.trim()) || waitingFromServer
  const showCatalogHint =
    Boolean(catalogHint) &&
    !listingId &&
    messages.length === 0 &&
    !historyPending &&
    !history.isLoading &&
    !streaming

  return (
    <section className="flex min-h-0 flex-1 flex-col">
      {showHeader ? (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          {title?.trim() ? <strong className="text-base">{title}</strong> : <span />}
          {waitingFromServer ? (
            <span className="chip chip-waiting">Waiting on confirm</span>
          ) : null}
        </div>
      ) : null}
      {showCatalogHint ? (
        <p className="mb-3 text-[13px] leading-normal text-muted-foreground">{catalogHint}</p>
      ) : null}
      {threadError ? <ErrorState message={humanizeError(threadError)} /> : null}
      {history.isError ? <ErrorState message={humanizeError(history.error)} /> : null}
      <div
        ref={transcriptRef}
        data-testid="session-transcript-scroll"
        className={cn(SESSIONS_TRANSCRIPT_SCROLLER_CLASS)}
      >
        {historyPending || (history.isLoading && !streaming) ? (
          <TranscriptSkeleton />
        ) : (
          <div className="flex flex-col gap-4">
            <StreamTranscript
              messages={messages}
              draft={draft}
              tools={tools}
              toolsByAssistantTurn={toolsByAssistantTurn}
              stop={showLiveAnswer ? terminalStop : null}
              answer={showLiveAnswer ? terminalAnswer : null}
              unverified={unverified}
              cached={cached}
              error={streamError}
              waiting={awaiting}
              onTryAgain={() => {
                void retryAsk(lastQuestion.current)
              }}
            />
            {showCard && sessionId ? (
              <div className="flex flex-col items-start gap-1">
                <span className="text-xs text-muted-foreground">Agent</span>
                <ConfirmCard
                  sessionId={sessionId}
                  tool={cardTool}
                  arguments={cardArgs}
                  onCleared={() => setShowConfirm(false)}
                  onInvalidateSessions={() => {
                    void queryClient.invalidateQueries({ queryKey: investorKeys.sessions })
                    void queryClient.invalidateQueries({
                      queryKey: ['investor', 'card', sessionId],
                    })
                    void queryClient.invalidateQueries({
                      queryKey: ['investor', 'messages', sessionId],
                    })
                  }}
                />
              </div>
            ) : null}
          </div>
        )}
      </div>
      <Form {...form}>
        <form
          className="mt-4 flex shrink-0 flex-wrap items-end gap-2.5 border-t border-border pt-4"
          onSubmit={form.handleSubmit(async (values) => {
            if (!sessionId || streaming) return
            lastQuestion.current = values.question
            await retryAsk(values.question)
            form.reset({ question: '' })
            onSeedConsumed?.()
          })}
        >
          <FormField
            control={form.control}
            name="question"
            render={({ field }) => (
              <FormItem className="min-w-0 flex-1 basis-[260px]">
                <FormLabel className="sr-only">Your question</FormLabel>
                <FormControl>
                  <Input placeholder={placeholder} disabled={!sessionId || streaming} {...field} />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <Button type="submit" disabled={!sessionId || streaming}>
            {streaming ? streamingLabel : submitLabel}
          </Button>
        </form>
      </Form>
    </section>
  )
}