import type { RouteObject } from 'react-router-dom'
import { Navigate, useLocation } from 'react-router-dom'

import { JobDetailPage } from '@/features/investor/JobDetailPage'
import { JobsPage } from '@/features/investor/JobsPage'
import { ListingThreadPage } from '@/features/investor/ListingThreadPage'
import { SessionsPage } from '@/features/investor/SessionsPage'
import { WatchlistPage } from '@/features/investor/WatchlistPage'

function AskRedirect() {
  const { search } = useLocation()
  return <Navigate to={`/sessions${search}`} replace />
}

function LegacySessionsAskRedirect() {
  const { search } = useLocation()
  return <Navigate to={`/sessions${search}`} replace />
}

export const routes: RouteObject[] = [
  { path: 'watchlist', element: <WatchlistPage /> },
  { path: 'ask', element: <AskRedirect /> },
  { path: 'sessions', element: <SessionsPage /> },
  { path: 'sessions/:sessionId', element: <SessionsPage /> },
  { path: 'sessions/ask', element: <LegacySessionsAskRedirect /> },
  { path: 'jobs', element: <JobsPage /> },
  { path: 'jobs/:jobId', element: <JobDetailPage /> },
  { path: 'listings/:listingId/thread', element: <ListingThreadPage /> },
]