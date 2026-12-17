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
  /** Uploaded filename or link URL from the source row. */
  source_locator?: string | null
  published: boolean
  name?: string | null
  deal_type?: string | null
  property_type?: string | null
  type_other?: string | null
  total_price?: number | null
  size_sqft?: number | null
  condition?: string | null
  region?: string | null
  postal_code?: string | null
  amenities?: string | null
  seller?: string | null
  /** Ingest jobs that created or upserted this listing. Detail payload only. */
  jobs?: ListingJob[]
  /** One record per save, thread, detail request, and offer. Detail payload only. */
  engagement?: EngagementRecord[]
}

export type ListingJob = {
  id: string
  status?: string | null
  created?: string | null
  finished?: string | null
  /** Username of the account that submitted the job. Empty when it was not stored. */
  initiator?: string | null
}

export type ListingsResponse = {
  listings: DeskListing[]
}

export type CardEditBody = {
  name?: string | null
  deal_type?: string | null
  property_type?: string | null
  type_other?: string | null
  total_price?: number | null
  size_sqft?: number | null
  condition?: string | null
  region?: string | null
  postal_code?: string | null
  amenities?: string | null
  seller?: string | null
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
  submissions_used?: number
  submissions_cap?: number
  submissions_revoked?: boolean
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

/** One engagement fact for a listing. Identity fields are not part of this payload. */
export type EngagementRecord = {
  kind: string
  activity_at?: string | null
  status?: string | null
  pending_tool?: string | null
  title?: string | null
  body?: string | null
  property?: string | null
  price?: number | null
  terms?: string | null
} & Record<string, unknown>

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