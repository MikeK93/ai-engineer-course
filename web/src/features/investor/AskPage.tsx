import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useForm } from 'react-hook-form'
import { useSearchParams } from 'react-router-dom'
import { z } from 'zod'

import { ErrorState } from '@/components/desk/ErrorState'
import { TranscriptSkeleton } from '@/components/desk/pageSkeletons'
import { StreamTranscript } from '@/components/desk/StreamTranscript'
import type { TranscriptTool } from '@/components/desk/StreamTranscript'
import { Button } from '@/components/ui/button'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@/components/ui/form'
import { humanizeError } from '@/features/auth/access'
import { getSessionMessages } from '@/features/investor/api'
import { useAskThread } from '@/features/investor/queries'
import { consumeSseAsk } from '@/features/investor/sse'

const askSchema = z.object({
  question: z.string().min(1, 'Question is required'),
})

type AskValues = z.infer<typeof askSchema>

export function AskPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const seeded = searchParams.get('q') ?? ''
  const seededOnce = useRef(false)
  const queryClient = useQueryClient()
  const thread = useAskThread()
  const sessionId = thread.data?.session_id
  const [draft, setDraft] = useState('')
  const [tools, setTools] = useState<TranscriptTool[]>([])
  const [terminalStop, setTerminalStop] = useState<string | null>(null)
  const [terminalAnswer, setTerminalAnswer] = useState<string | null>(null)
  const [unverified, setUnverified] = useState(false)
  const [cached, setCached] = useState(false)
  const [streamError, setStreamError] = useState<string | null>(null)
  const [streaming, setStreaming] = useState(false)
  const history = useQuery({
    queryKey: ['investor', 'messages', sessionId],
    queryFn: () => getSessionMessages(sessionId ?? ''),
    enabled: Boolean(sessionId),
  })
  const form = useForm<AskValues>({
    resolver: zodResolver(askSchema),
    defaultValues: { question: seeded },
  })

  useEffect(() => {
    if (!seeded || seededOnce.current) return
    seededOnce.current = true
    form.setValue('question', seeded)
  }, [seeded, form])

  const stored = history.data?.messages ?? []
  const last = stored[stored.length - 1]
  const echoed = terminalAnswer != null && last?.content === terminalAnswer
  const messages = echoed ? stored.slice(0, -1) : stored

  return (
    <div className="mx-auto flex w-full max-w-[900px] flex-col">
      <section className="panel flex flex-col gap-4">
        <Form {...form}>
          <form
            className="flex flex-col gap-3"
            onSubmit={form.handleSubmit(async (values) => {
              if (!sessionId || streaming) return
              setStreaming(true)
              setStreamError(null)
              setDraft('')
              setTools([])
              setTerminalStop(null)
              setTerminalAnswer(null)
              setUnverified(false)
              setCached(false)
              try {
                const result = await consumeSseAsk(
                  `/sessions/${encodeURIComponent(sessionId)}/ask`,
                  { question: values.question },
                  undefined,
                  {
                    onDraftDelta: (chunk) => setDraft((prev) => prev + chunk),
                    onDraftClear: () => setDraft(''),
                    onToolStart: (tool) =>
                      setTools((prev) => [
                        ...prev.filter((row) => row.id !== tool.id),
                        tool,
                      ]),
                    onToolResult: (tool) =>
                      setTools((prev) => [
                        ...prev.filter((row) => row.id !== tool.id),
                        tool,
                      ]),
                  },
                )
                const terminal = result.done ?? result.failed
                setDraft('')
                setTerminalStop(terminal?.stop ?? null)
                setTerminalAnswer(terminal?.answer ?? null)
                setUnverified(terminal?.unverified === true)
                setCached(terminal?.cached === true)
                void queryClient.invalidateQueries({
                  queryKey: ['investor', 'messages', sessionId],
                })
                form.reset({ question: '' })
                if (searchParams.get('q')) setSearchParams({}, { replace: true })
              } catch (caught) {
                setStreamError(humanizeError(caught))
              } finally {
                setStreaming(false)
              }
            })}
          >
            <FormField
              control={form.control}
              name="question"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Your question</FormLabel>
                  <FormControl>
                    <textarea
                      rows={3}
                      className="field"
                      placeholder="Ask about the catalog in general"
                      disabled={streaming}
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="max-w-[560px] text-[13px] leading-normal text-muted-foreground">
                This session is not tied to one listing. To request more details or
                make an offer, open a listing thread.
              </span>
              <Button type="submit" disabled={!sessionId || streaming}>
                {streaming ? 'Asking…' : 'Ask'}
              </Button>
            </div>
          </form>
        </Form>
        {thread.isError ? <ErrorState message={humanizeError(thread.error)} /> : null}
        {history.isError ? <ErrorState message={humanizeError(history.error)} /> : null}
        {history.isLoading && !streaming ? (
          <TranscriptSkeleton />
        ) : (
          <StreamTranscript
            messages={messages}
            draft={draft}
            tools={tools}
            stop={terminalStop}
            answer={terminalAnswer}
            unverified={unverified}
            cached={cached}
            error={streamError}
          />
        )}
      </section>
    </div>
  )
}
