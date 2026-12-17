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
}

export type SearchResponse = {
  listings: PublicListing[]
  filters?: Record<string, string | number | null>
  blocked?: boolean
  guardrail?: boolean
}