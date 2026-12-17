import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useParams } from 'react-router-dom'
import { z } from 'zod'

import { ErrorState } from '@/components/desk/ErrorState'
import { ListingSideSkeleton, TranscriptSkeleton } from '@/components/desk/pageSkeletons'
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
import { Input } from '@/components/ui/input'
import { ApiError } from '@/api/client'
import { humanizeError } from '@/features/auth/access'
import {
  formatCapRate,
  formatNoi,
  formatPrice,
  formatSize,
} from '@/features/guest/format'
import { usePublishedListing } from '@/features/guest/queries'
import { ConfirmCard } from '@/features/investor/ConfirmCard'
import { getSessionCard, getSessionMessages } from '@/features/investor/api'
import {
  investorKeys,
  useListingThread,
  useSessions,
} from '@/features/investor/queries'
import { consumeSseAsk } from '@/features/investor/sse'
import { rememberThread } from '@/features/investor/threadMemory'

const threadSchema = z.object({
  question: z.string().min(1, 'Question is required'),
})

type ThreadValues = z.infer<typeof threadSchema>

export function ListingThreadPage() {
  const { listingId = '' } = useParams<{ listingId: string }>()
  const queryClient = useQueryClient()
  const thread = useListingThread(listingId)
  const published = usePublishedListing(listingId)
  const sessions = useSessions()
  const [draft, setDraft] = useState('')
  const [tools, setTools] = useState<TranscriptTool[]>([])
  const [terminalStop, setTerminalStop] = useState<string | null>(null)
  const [terminalAnswer, setTerminalAnswer] = useState<string | null>(null)
  const [unverified, setUnverified] = useState(false)
  const [cached, setCached] = useState(false)
  const [streamError, setStreamError] = useState<string | null>(null)
  const [streaming, setStreaming] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)

  const sessionId = thread.data?.session_id
  const sessionRow = sessions.data?.sessions.find(
    (row) => row.session_id === sessionId,
  )
  const waitingFromServer = sessionRow?.waiting === true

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
    if (sessionId && listingId) rememberThread(sessionId, listingId)
  }, [sessionId, listingId])

  const form = useForm<ThreadValues>({
    resolver: zodResolver(threadSchema),
    defaultValues: { question: '' },
  })

  const cardTool = card.data?.tool ?? sessionRow?.tool
  const cardArgs = card.data?.arguments ?? sessionRow?.arguments
  const showCard =
    Boolean(sessionId) &&
    (card.data != null || waitingFromServer || showConfirm)

  if (!listingId) {
    return <ErrorState message="This listing is not in the catalog." />
  }

  const address = published.data?.address
  const cardListing = published.data

  return (
    <div className="flex flex-col">
      <Link
        to={`/listings/${encodeURIComponent(listingId)}`}
        className="back-link w-fit"
      >
        Back to listing
      </Link>
      <div className="flex flex-wrap items-start gap-6">
      <div className="min-w-0 flex-[2] basis-[560px]">
      <section className="panel">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3.5">
        <strong className="text-base">
          {address ? `Thread: ${address}` : 'Listing thread'}
        </strong>
        {waitingFromServer ? (
          <span className="chip chip-waiting">Waiting on confirm</span>
        ) : null}
      </div>
      {thread.isError ? (
        <ErrorState
          message={
            thread.error instanceof ApiError && thread.error.status === 404
              ? 'This listing is not in the catalog.'
              : humanizeError(thread.error)
          }
        />
      ) : null}
      {showCard && sessionId ? (
        <ConfirmCard
          sessionId={sessionId}
          tool={cardTool}
          arguments={cardArgs}
          onCleared={() => setShowConfirm(false)}
          onInvalidateSessions={() => {
            void queryClient.invalidateQueries({
              queryKey: investorKeys.sessions,
            })
            void queryClient.invalidateQueries({
              queryKey: ['investor', 'card', sessionId],
            })
          }}
        />
      ) : null}
      <Form {...form}>
        <form
          className="mt-4 flex flex-wrap items-end gap-2.5 border-t border-border pt-4"
          onSubmit={form.handleSubmit(async (values) => {
            if (!sessionId) return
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
                    setTools((prev) => [...prev.filter((row) => row.id !== tool.id), tool]),
                  onToolResult: (tool) =>
                    setTools((prev) => {
                      const rest = prev.filter((row) => row.id !== tool.id)
                      return [...rest, tool]
                    }),
                },
              )
              const terminal = result.done ?? result.failed
              setDraft('')
              setTerminalStop(terminal?.stop ?? null)
              setTerminalAnswer(terminal?.answer ?? null)
              setUnverified(terminal?.unverified === true)
              setCached(terminal?.cached === true)
              if (terminal?.stop === 'confirm') {
                setShowConfirm(true)
                void queryClient.invalidateQueries({
                  queryKey: investorKeys.sessions,
                })
                void queryClient.invalidateQueries({
                  queryKey: ['investor', 'card', sessionId],
                })
              }
              void queryClient.invalidateQueries({
                queryKey: ['investor', 'messages', sessionId],
              })
              form.reset({ question: '' })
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
                <FormLabel className="sr-only">Question</FormLabel>
                <FormControl>
                  <Input
                    placeholder="Ask about this listing"
                    disabled={!sessionId || streaming}
                    className="min-w-0 flex-1 basis-[260px]"
                    {...field}
                  />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <Button type="submit" disabled={!sessionId || streaming}>
            {streaming ? 'Streaming…' : 'Ask in thread'}
          </Button>
        </form>
      </Form>
      {history.isError && history.error instanceof ApiError ? (
        <ErrorState message={humanizeError(history.error)} />
      ) : null}
      {thread.isPending || history.isLoading ? (
        <TranscriptSkeleton />
      ) : (
        <StreamTranscript
          messages={history.data?.messages}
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
      {published.isPending ? <ListingSideSkeleton /> : null}
      {cardListing ? (
        <aside className="flex min-w-0 flex-1 basis-[280px] flex-col gap-5">
          <section className="panel">
            <h2 className="m-0 mb-3.5 text-base font-semibold">This listing</h2>
            <div className="grid grid-cols-2 gap-4">
              <SideMetric label="Price" value={formatPrice(cardListing.price)} />
              <SideMetric label="Cap rate" value={formatCapRate(cardListing.cap_rate)} />
              <SideMetric label="NOI" value={formatNoi(cardListing.noi)} />
              <SideMetric label="Size" value={formatSize(cardListing.size)} />
            </div>
            <div className="mt-4">
              <Link to={`/listings/${encodeURIComponent(listingId)}`} className="font-semibold">
                Open listing card
              </Link>
            </div>
          </section>
        </aside>
      ) : null}
      </div>
    </div>
  )
}

function SideMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="metric-label">{label}</span>
      <span className="text-base font-semibold tabular-nums">{value}</span>
    </div>
  )
}
