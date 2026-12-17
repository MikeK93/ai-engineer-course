import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'

import { EmptyState } from '@/components/desk/EmptyState'
import { PageTitle } from '@/components/desk/PageTitle'
import { ListingSideSkeleton } from '@/components/desk/pageSkeletons'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { XIcon } from 'lucide-react'
import { ApiError } from '@/api/client'
import { humanizeError } from '@/features/auth/access'
import {
  formatCapRate,
  formatNoi,
  formatPrice,
  formatSize,
} from '@/features/guest/format'
import { usePublishedListing } from '@/features/guest/queries'
import { createSession, deleteSession, renameSession } from '@/features/investor/api'
import { SessionThreadChat } from '@/features/investor/SessionThreadChat'
import { SessionsThreadList } from '@/features/investor/SessionsThreadList'
import {
  readSessionsWideLayout,
  SESSIONS_SIDEBAR_MEDIA,
  SESSIONS_VIEWPORT_HEIGHT_CLASS,
} from '@/features/investor/sessionsLayout'
import {
  findByListingId,
  findBySessionId,
  labelForSession,
  listingIdForRow,
  pickDefaultSession,
  sidebarSessions,
} from '@/features/investor/sessionThreads'
import {
  investorKeys,
  useListingThread,
  useSessions,
} from '@/features/investor/queries'
import { rememberThread } from '@/features/investor/threadMemory'
import { forgetSessionTools } from '@/features/investor/turnToolsMemory'
import type { InvestorSession } from '@/features/investor/types'
import { cn } from '@/lib/utils'

type SessionsPageProps = {
  focusListingId?: string
}

export function SessionsPage({ focusListingId: focusListingIdProp }: SessionsPageProps = {}) {
  const { sessionId: sessionIdParam } = useParams<{ sessionId?: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const seededQuestion = searchParams.get('q') ?? ''
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const sessionsQuery = useSessions()
  const rows = sidebarSessions(sessionsQuery.data?.sessions ?? [])
  const focusListingId = focusListingIdProp ?? ''
  const listingThread = useListingThread(focusListingId)
  const [starting, setStarting] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const seedHandled = useRef(false)
  const qBootstrapped = useRef(false)

  const activeRow = resolveActiveRow({
    rows,
    sessionIdParam,
    focusListingId,
    listingSessionId: listingThread.data?.session_id,
  })

  const activeListingId =
    focusListingId || (activeRow ? listingIdForRow(activeRow) : undefined)
  const activeSessionId =
    listingThread.data?.session_id ?? activeRow?.session_id ?? sessionIdParam

  useEffect(() => {
    if (activeSessionId && activeListingId) {
      rememberThread(activeSessionId, activeListingId)
    }
  }, [activeSessionId, activeListingId])

  useEffect(() => {
    if (!seededQuestion || qBootstrapped.current || focusListingId) return
    if (sessionIdParam) return
    qBootstrapped.current = true
    void (async () => {
      setStarting(true)
      try {
        const { session_id } = await createSession()
        await queryClient.invalidateQueries({ queryKey: investorKeys.sessions })
        navigate(
          `/sessions/${encodeURIComponent(session_id)}?q=${encodeURIComponent(seededQuestion)}`,
          { replace: true },
        )
      } finally {
        setStarting(false)
      }
    })()
  }, [seededQuestion, sessionIdParam, focusListingId, navigate, queryClient])

  const published = usePublishedListing(activeListingId ?? '')
  const sessionRow = activeRow

  async function startSession() {
    setStarting(true)
    try {
      const { session_id } = await createSession()
      await queryClient.invalidateQueries({ queryKey: investorKeys.sessions })
      navigate(`/sessions/${encodeURIComponent(session_id)}`)
      setDrawerOpen(false)
    } finally {
      setStarting(false)
    }
  }

  function selectRow(row: InvestorSession) {
    setDrawerOpen(false)
    const listingId = listingIdForRow(row)
    if (listingId) {
      navigate(`/listings/${encodeURIComponent(listingId)}/thread`)
      return
    }
    navigate(`/sessions/${encodeURIComponent(row.session_id)}`)
  }

  async function renameRow(row: InvestorSession, name: string) {
    await renameSession(row.session_id, name)
    await queryClient.invalidateQueries({ queryKey: investorKeys.sessions })
  }

  async function removeRow(row: InvestorSession) {
    await deleteSession(row.session_id)
    forgetSessionTools(row.session_id)
    await queryClient.invalidateQueries({ queryKey: investorKeys.sessions })
    const removedActive =
      row.session_id === activeSessionId ||
      (listingIdForRow(row) != null && listingIdForRow(row) === activeListingId)
    if (removedActive) {
      const remaining = rows.filter((session) => session.session_id !== row.session_id)
      const next = remaining[0]
      if (!next) {
        navigate('/sessions', { replace: true })
        return
      }
      selectRow(next)
    }
  }

  const mainTitle = activeListingId
    ? published.data?.address ?? 'Listing thread'
    : undefined

  const showEmptyMain =
    Boolean(sessionsQuery.data) &&
    rows.length === 0 &&
    !activeSessionId &&
    !starting &&
    !focusListingId

  const threadListProps = {
    rows,
    activeSessionId,
    activeListingId,
    starting,
    pending: sessionsQuery.isPending,
    error: sessionsQuery.isError ? sessionsQuery.error : null,
    onStart: () => void startSession(),
    onSelect: selectRow,
    onRemove: (row: InvestorSession) => void removeRow(row),
    onRename: (row: InvestorSession, name: string) => void renameRow(row, name),
  }

  const wideThreads = useWideLayout()

  return (
    <div
      data-testid="sessions-viewport"
      className={cn('flex flex-col', SESSIONS_VIEWPORT_HEIGHT_CLASS)}
    >
      <div className="page-head mb-4">
        <PageTitle>Sessions</PageTitle>
      </div>
      <div className="flex min-h-0 flex-1 flex-col border-y border-border md:flex-row">
        {wideThreads ? (
          <aside className="flex min-h-0 w-56 shrink-0 flex-col border-b border-border bg-sidebar px-2 py-3 md:w-60 md:border-r md:border-b-0">
            <SessionsThreadList {...threadListProps} />
          </aside>
        ) : null}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          {!wideThreads ? (
            <div className="flex shrink-0 items-center gap-2 border-b border-border bg-card px-3 py-2">
              <Dialog open={drawerOpen} onOpenChange={setDrawerOpen}>
                <DialogTrigger render={<Button variant="outline" size="sm" />}>
                  Threads
                </DialogTrigger>
                <DialogContent
                  showCloseButton={false}
                  className="fixed top-0 left-0 flex h-full max-h-none w-[min(100vw-2rem,18rem)] max-w-none translate-x-0 translate-y-0 flex-col gap-0 rounded-none border-r border-border bg-sidebar p-0 sm:max-w-none"
                >
                  <DialogHeader className="flex shrink-0 flex-row items-center justify-between gap-2 border-b border-border px-3 py-2.5">
                    <DialogTitle className="text-base">Threads</DialogTitle>
                    <DialogClose
                      render={
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="min-h-9 shrink-0"
                          aria-label="Close"
                        />
                      }
                    >
                      <XIcon className="size-4 shrink-0" aria-hidden />
                      <span className="text-sm font-medium">Close</span>
                    </DialogClose>
                  </DialogHeader>
                  <div className="flex min-h-0 flex-1 flex-col px-3 py-3">
                    <SessionsThreadList {...threadListProps} />
                  </div>
                </DialogContent>
              </Dialog>
              {activeRow ? (
                <span className="min-w-0 truncate text-sm font-medium text-foreground">
                  {labelForSession(activeRow)}
                </span>
              ) : null}
            </div>
          ) : null}
          <div className="flex min-h-0 flex-1 flex-col gap-4 p-3 md:flex-row md:flex-nowrap md:items-stretch md:p-4">
            {showEmptyMain ? (
              <section className="panel flex flex-1 flex-col items-start justify-center gap-3 px-6 py-10">
                <EmptyState message="Pick a thread on the left, or start a new session." />
              </section>
            ) : (
              <section className="panel flex min-h-0 min-w-0 flex-1 flex-col p-4 md:min-w-[420px] md:flex-[2]">
                <SessionThreadChat
                  key={activeSessionId ?? 'none'}
                  sessionId={activeSessionId}
                  listingId={activeListingId}
                  title={mainTitle}
                  catalogHint={
                    activeListingId
                      ? undefined
                      : 'General catalog questions live here. To request details or make an offer on a listing, open that listing’s thread.'
                  }
                  placeholder={
                    activeListingId
                      ? 'Ask about this listing'
                      : 'Ask about the catalog in general'
                  }
                  submitLabel={activeListingId ? 'Ask in thread' : 'Ask'}
                  streamingLabel={activeListingId ? 'Streaming…' : 'Asking…'}
                  seededQuestion={seededQuestion}
                  onSeedConsumed={() => {
                    if (!seededQuestion || seedHandled.current) return
                    seedHandled.current = true
                    setSearchParams({}, { replace: true })
                  }}
                  waitingFromServer={sessionRow?.waiting === true}
                  sessionTool={sessionRow?.tool}
                  sessionArguments={sessionRow?.arguments}
                  historyPending={Boolean(focusListingId) && listingThread.isPending}
                  threadError={
                    focusListingId && listingThread.isError
                      ? listingThread.error instanceof ApiError &&
                          listingThread.error.status === 404
                        ? 'This listing is not in the catalog.'
                        : listingThread.error
                      : undefined
                  }
                />
              </section>
            )}
            {activeListingId ? (
              published.isPending ? (
                <ListingSideSkeleton />
              ) : published.data ? (
                <aside className="flex min-w-0 flex-1 basis-[280px] flex-col gap-5">
                  <section className="panel">
                    <h2 className="m-0 mb-3.5 text-base font-semibold">This listing</h2>
                    <div className="grid grid-cols-2 gap-4">
                      <SideMetric
                        label="Total price"
                        value={formatPrice(published.data.total_price ?? null)}
                      />
                      <SideMetric
                        label="Cap rate"
                        value={formatCapRate(published.data.cap_rate)}
                      />
                      <SideMetric label="NOI" value={formatNoi(published.data.noi)} />
                      <SideMetric label="Size" value={formatSize(published.data.size)} />
                    </div>
                    <div className="mt-4">
                      <Link
                        to={`/listings/${encodeURIComponent(activeListingId)}`}
                        className="font-semibold"
                      >
                        Open listing card
                      </Link>
                    </div>
                  </section>
                </aside>
              ) : null
            ) : null}
          </div>
        </div>
      </div>
    </div>
  )
}

function resolveActiveRow(args: {
  rows: InvestorSession[]
  sessionIdParam?: string
  focusListingId: string
  listingSessionId?: string
}): InvestorSession | undefined {
  const { rows, sessionIdParam, focusListingId, listingSessionId } = args
  if (focusListingId) {
    return (
      findByListingId(rows, focusListingId) ??
      (listingSessionId
        ? { session_id: listingSessionId, listing_id: focusListingId }
        : undefined)
    )
  }
  if (sessionIdParam) {
    return findBySessionId(rows, sessionIdParam) ?? { session_id: sessionIdParam }
  }
  return pickDefaultSession(rows)
}

function useWideLayout() {
  const [wide, setWide] = useState(readSessionsWideLayout)
  useEffect(() => {
    const media = window.matchMedia?.(SESSIONS_SIDEBAR_MEDIA)
    if (!media) return
    const onChange = () => setWide(media.matches)
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])
  return wide
}

function SideMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="metric-label">{label}</span>
      <span className="text-base font-semibold tabular-nums">{value}</span>
    </div>
  )
}