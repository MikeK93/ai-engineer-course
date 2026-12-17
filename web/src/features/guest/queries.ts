import { useQuery } from '@tanstack/react-query'

import { ApiError, apiJson } from '@/api/client'

import type { PublicListing, SearchResponse } from '@/features/guest/types'

export function searchQueryKey(q: string) {
  return ['guest', 'search', q] as const
}

export function listingQueryKey(id: string) {
  return ['guest', 'listing', id] as const
}

function searchPath(q: string): string {
  const params = new URLSearchParams()
  if (q) {
    params.set('q', q)
  }
  const query = params.toString()
  return query ? `/search?${query}` : '/search'
}

export function useCatalogSearch(q: string) {
  const term = q.trim()
  return useQuery({
    queryKey: searchQueryKey(term),
    enabled: term.length > 0,
    queryFn: async () => {
      try {
        return await apiJson<SearchResponse>(searchPath(term))
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) {
          return { listings: [] }
        }
        throw error
      }
    },
  })
}

export function usePublishedListing(listingId: string) {
  return useQuery({
    queryKey: listingQueryKey(listingId),
    queryFn: () => apiJson<PublicListing>(`/listings/${encodeURIComponent(listingId)}`),
    enabled: listingId.length > 0,
  })
}