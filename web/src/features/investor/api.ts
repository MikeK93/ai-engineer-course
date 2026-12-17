import { ApiError, apiJson } from '@/api/client'

import type {
  AskBody,
  AskResponse,
  ConfirmBody,
  ConfirmResponse,
  JobsResponse,
  ListingBatchBody,
  OpenThreadResponse,
  SaveWatchBody,
  SessionCard,
  SessionsResponse,
  ShortlistCompareBody,
  StartJobResponse,
  ThreadMessage,
  WatchlistResponse,
} from '@/features/investor/types'

export function getWatchlist() {
  return apiJson<WatchlistResponse>('/watchlist')
}

export function saveWatchlist(body: SaveWatchBody) {
  return apiJson<SaveWatchBody>('/watchlist', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function postAsk(body: AskBody) {
  return apiJson<AskResponse>('/ask', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function openListingThread(listingId: string) {
  return apiJson<OpenThreadResponse>(
    `/listings/${encodeURIComponent(listingId)}/thread`,
    { method: 'POST' },
  )
}

export function openAskThread() {
  return apiJson<OpenThreadResponse>('/ask/thread', { method: 'POST' })
}

export function listSessions() {
  return apiJson<SessionsResponse>('/sessions')
}

export function confirmSession(sessionId: string, body: ConfirmBody) {
  return apiJson<ConfirmResponse>(
    `/sessions/${encodeURIComponent(sessionId)}/confirm`,
    {
      method: 'POST',
      body: JSON.stringify(body),
    },
  )
}

export function listJobs() {
  return apiJson<JobsResponse>('/jobs')
}

export function startListingBatch(body: ListingBatchBody) {
  return apiJson<StartJobResponse>('/jobs/listing-batch', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function startShortlistCompare(body: ShortlistCompareBody) {
  return apiJson<StartJobResponse>('/jobs/shortlist-compare', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function getSessionMessages(sessionId: string) {
  return apiJson<{ messages: ThreadMessage[] }>(
    `/sessions/${encodeURIComponent(sessionId)}/messages`,
  )
}

export async function getSessionCard(
  sessionId: string,
): Promise<SessionCard | null> {
  try {
    return await apiJson<SessionCard>(
      `/sessions/${encodeURIComponent(sessionId)}/card`,
    )
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}