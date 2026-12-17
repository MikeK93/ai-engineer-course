/** Desk listing row (`GET /desk/listings`, open, edit, publish). */
export type DeskListing = {
  id: string
  broker_id: string
  address: string
  city: string
  price: number | null
  noi: number | null
  cap_rate: number | null
  size: number | null
  as_of: string | null
  source_id: string
  published: boolean
}

export type ListingsResponse = {
  listings: DeskListing[]
}

export type CardEditBody = {
  price?: number | null
  noi?: number | null
  cap_rate?: number | null
  size?: number | null
  as_of?: string | null
}

export type DeskJob = {
  id: string
  kind: string
  created?: string | null
  finished?: string | null
}

export type JobsResponse = {
  jobs: DeskJob[]
}

export type SourceRow = {
  id: string
  broker_id: string
  kind: 'file' | 'link'
  locator: string
  body: string
  submitted_at: string
  listing_count?: number
}

export type SourcesResponse = {
  sources: SourceRow[]
}

export type SourceSubmitBody =
  | { url: string }
  | { filename: string; body: string }

export type SourceSubmitResponse = {
  job_id: string
  source_id: string
}

export type SentRow = {
  listing_id: string
  tool: string
  arguments: Record<string, unknown>
}

export type SentResponse = {
  sent: SentRow[]
}

export type EngagementRow = {
  listing_id: string
  saves: number
  threads: number
  requests: number
  offers: number
}

export type EngagementResponse = {
  listings: EngagementRow[]
}

export type GuardrailEventRow = {
  time: string
  kind: string
  listing_id: string
  outcome: string
}

export type GuardrailsResponse = {
  events: GuardrailEventRow[]
}