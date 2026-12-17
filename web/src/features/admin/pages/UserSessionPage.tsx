import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'

import { ApiError, apiJson } from '@/api/client'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { TranscriptSkeleton } from '@/components/desk/pageSkeletons'
import { StreamTranscript } from '@/components/desk/StreamTranscript'
import type { AdminSessionResponse } from '@/features/admin/types'
import { humanizeError } from '@/features/auth/access'

export function UserSessionPage() {
  const { userId, sessionId } = useParams<{ userId: string; sessionId: string }>()
  const query = useQuery({
    queryKey: ['admin', 'users', userId, 'sessions', sessionId],
    enabled: Boolean(userId && sessionId),
    queryFn: () =>
      apiJson<AdminSessionResponse>(`/admin/users/${userId}/sessions/${sessionId}`),
  })
  const missing = query.error instanceof ApiError && query.error.status === 404

  return (
    <div className="mx-auto flex w-full max-w-[900px] flex-col">
      <Link to={`/admin/users/${userId}`} className="back-link w-fit">
        Back to user
      </Link>
      <div className="page-head">
        <PageTitle>Session transcript</PageTitle>
      </div>
      {sessionId ? (
        <p className="font-mono text-xs text-muted-foreground">{sessionId}</p>
      ) : null}
      {query.isPending ? (
        <section className="panel">
          <TranscriptSkeleton />
        </section>
      ) : null}
      {query.isError ? (
        <ErrorState
          message={
            missing ? 'This session is not available.' : humanizeError(query.error)
          }
        />
      ) : null}
      {query.data ? (
        <section className="panel">
          <StreamTranscript
            messages={query.data.messages}
            testId="session-messages"
            review
          />
        </section>
      ) : null}
    </div>
  )
}
