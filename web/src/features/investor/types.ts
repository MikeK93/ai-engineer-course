/** `GET /watchlist` */
export type WatchlistResponse = {
  listing_ids: string[]
}

/** `POST /watchlist` body */
export type SaveWatchBody = {
  listing_id: string
}

/** `POST /ask` and terminal SSE `done` */
export type AskResponse = {
  answer: string | null
  stop: string
  unverified?: boolean
  cached?: boolean
}

/** `POST /ask` / stream body */
export type AskBody = {
  question: string
}

/** `POST /listings/{id}/thread` */
export type OpenThreadResponse = {
  session_id: string
}

export type InvestorSession = {
  session_id: string
  name?: string
  listing_id?: string
  listing_label?: string
  activity_at?: string
  ask?: boolean
  waiting?: boolean
  tool?: string
  arguments?: Record<string, unknown>
}

export type ThreadTool = {
  id?: string
  name: string
  status?: string
  at?: string
}

export type ThreadMessage = {
  role: string
  content: string
  at?: string
  tools?: ThreadTool[]
}

export type SessionCard = {
  tool: string
  arguments: Record<string, unknown>
}

/** `GET /sessions` */
export type SessionsResponse = {
  sessions: InvestorSession[]
}

/** `POST /sessions/{id}/confirm` */
export type ConfirmBody = {
  allow?: boolean
  close?: boolean
}

export type ConfirmResponse = {
  allow: boolean
}

export type InvestorJob = {
  id: string
  kind: string
}

/** `GET /jobs` */
export type JobsResponse = {
  jobs: InvestorJob[]
}

/** `POST /jobs/listing-batch` */
export type ListingBatchBody = {
  questions: string[]
}

/** `POST /jobs/shortlist-compare` */
export type ShortlistProperty = {
  name: string
  rent?: number | null
  area?: number | null
}

export type ShortlistCompareBody = {
  properties: ShortlistProperty[]
}

export type StartJobResponse = {
  job_id: string
}