/** Public listing fields from `GET /search` and `GET /listings/{listing_id}`. */
export type PublicListing = {
  id: string
  address: string
  city: string
  price: number | null
  noi: number | null
  cap_rate: number | null
  size: number | null
  as_of: string | null
}

export type SearchResponse = {
  listings: PublicListing[]
  filters?: Record<string, string | number | null>
  blocked?: boolean
  guardrail?: boolean
}