import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'

import { ApiError, apiJson } from '@/api/client'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { TranscriptSkeleton } from '@/components/desk/pageSkeletons'
import { StreamTranscript } from '@/components/desk/StreamTranscript'
import { humanizeError } from '@/features/auth/access'
import type { AdminSessionResponse } from '@/features/admin/types'

export function AdminSessionPage() {
  const { sessionId } = useParams<{ sessionId: string }>()

  const { data, isPending, isError, error } = useQuery({
    queryKey: ['admin', 'sessions', sessionId],
    enabled: Boolean(sessionId),
    queryFn: () =>
      apiJson<AdminSessionResponse>(`/admin/sessions/${sessionId}`),
  })

  const missing = error instanceof ApiError && error.status === 404

  return (
    <div className="mx-auto flex w-full max-w-[900px] flex-col">
      <Link to="/admin/guardrails" className="back-link w-fit">
        Back to guardrails
      </Link>
      <div className="page-head">
        <PageTitle>Session transcript</PageTitle>
        <p className="page-lede">Opened from a guardrail event.</p>
      </div>
      {sessionId ? (
        <p className="font-mono text-xs text-muted-foreground">{sessionId}</p>
      ) : null}
      {isPending ? (
        <section className="panel">
          <TranscriptSkeleton />
        </section>
      ) : null}
      {isError ? (
        <ErrorState
          message={
            missing
              ? 'This session is not available.'
              : humanizeError(error)
          }
        />
      ) : null}
      {data ? (
        <section className="panel">
          <StreamTranscript
            messages={data.messages}
            testId="session-messages"
            review
          />
        </section>
      ) : null}
    </div>
  )
}
