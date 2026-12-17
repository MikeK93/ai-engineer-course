import type { DeskListing } from '@/features/broker/types'

/** Response body for POST /users (no API key). */
export type CreateUserResponse = {
  username: string
  role: ProductRole
}

export type AdminUserRow = {
  id: string
  username: string
  role: ProductRole
}

export type AdminUsersResponse = {
  users: AdminUserRow[]
}

export type AdminUserSession = {
  session_id: string
  listing_id: string | null
  name: string
  waiting: boolean
}

export type AdminSavedListing = {
  listing_id: string
  address: string
  city: string
}

export type UserRateLimit = {
  limit: number
  remaining: number
  window_seconds: number
}

export type UserBudget = {
  spent_usd: number
  cap_usd: number
  key_usd?: number
  browser_usd?: number
}

export type UserSubmissions = {
  used: number
  cap: number
  revoked: boolean
}

export type UserLimits = {
  rate: UserRateLimit
  budget: UserBudget
  submissions?: UserSubmissions
}

export type AdminUserDetail = AdminUserRow & {
  sessions: AdminUserSession[]
  saved?: AdminSavedListing[]
  listings?: DeskListing[]
  limits: UserLimits
}

export type ProductRole = 'Investor' | 'Broker' | 'Admin'

export type CreateUserRequest = {
  username: string
  password: string
  role: ProductRole
}

export type AdminJobTool = {
  name?: string
  args?: Record<string, unknown> | null
}

export type AdminJobRow = {
  id: string
  kind: string
  status?: string | null
  created?: string | null
  finished?: string | null
}

export type AdminJobSource = {
  id: string
  kind: string
  locator: string
  viewable: boolean
}

export type AdminJobEvent = {
  at?: string | null
  status?: string | null
  trace_id?: string | null
}

export type AdminJobDetail = AdminJobRow & {
  error?: string | null
  result?: unknown
  pending_tool?: AdminJobTool | null
  source?: AdminJobSource | null
  events?: AdminJobEvent[] | null
  trace_id?: string | null
}

export type AdminJobsResponse = {
  jobs: AdminJobRow[]
}

export type GuardrailEvent = {
  time: string
  kind: string
  listing_id: string | null
  outcome: string
  question: string
  session_id: string | null
}

export type AdminGuardrailsResponse = {
  events: GuardrailEvent[]
}

export type SessionMessage = {
  role: string
  content: string
}

export type AdminSessionResponse = {
  messages: SessionMessage[]
}

export type MetricsSnapshot = {
  latency: {
    e2e_ms_avg: number | null
    e2e_ms_p50: number | null
    e2e_ms_p99: number | null
    ttft_ms_avg: number | null
    ttft_ms_p50: number | null
    ttft_ms_p99: number | null
  }
  traffic: {
    requests: number
    dont_know: number
    dont_know_share: number | null
  }
  errors: {
    rate_limit: number
    guard_block: number
    provider: number
  }
  saturation: {
    queue_depth: number
    rate_limit: number
    budget_cap_usd: number
    budget_used_usd: number
    budget_used_fraction: number | null
  }
  jobs?: {
    pending: number
    running: number
    needs_confirm: number
    needs_ocr: number
    done: number
    error: number
    duration_ms_p50: number | null
  }
}