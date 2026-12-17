import { apiJson } from '@/api/client'

import type {
  CardEditBody,
  DeskListing,
  EngagementResponse,
  GuardrailsResponse,
  JobsResponse,
  ListingsResponse,
  SentResponse,
  SourceSubmitBody,
  SourceSubmitResponse,
  SourcesResponse,
} from '@/features/broker/types'

export function fetchListings() {
  return apiJson<ListingsResponse>('/desk/listings')
}

export function fetchListing(listingId: string) {
  return apiJson<DeskListing>(`/desk/listings/${listingId}`)
}

export function saveListingCard(listingId: string, body: CardEditBody) {
  return apiJson<DeskListing>(`/desk/listings/${listingId}`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function publishListing(listingId: string) {
  return apiJson<DeskListing>(`/desk/listings/${listingId}/publish`, {
    method: 'POST',
  })
}

export function unpublishListing(listingId: string) {
  return apiJson<DeskListing>(`/desk/listings/${listingId}/unpublish`, {
    method: 'POST',
  })
}

export function deleteListing(listingId: string) {
  return apiJson<{ listing_id: string }>(`/desk/listings/${listingId}`, {
    method: 'DELETE',
  })
}

export function fetchJobs() {
  return apiJson<JobsResponse>('/desk/jobs')
}

export function fetchSources() {
  return apiJson<SourcesResponse>('/sources')
}

export function submitSource(body: SourceSubmitBody) {
  return apiJson<SourceSubmitResponse>('/sources', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function deleteSource(sourceId: string) {
  return apiJson<{ source_id: string }>(`/sources/${sourceId}`, {
    method: 'DELETE',
  })
}

export function fetchSent(listingId: string) {
  return apiJson<SentResponse>(`/desk/listings/${listingId}/sent`)
}

export function fetchEngagement() {
  return apiJson<EngagementResponse>('/desk/engagement')
}

export function fetchGuardrails() {
  return apiJson<GuardrailsResponse>('/desk/guardrails')
}