import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  confirmSession,
  getWatchlist,
  listJobs,
  listSessions,
  openListingThread,
  postAsk,
  removeWatchlist,
  saveWatchlist,
  startListingBatch,
  startShortlistCompare,
} from '@/features/investor/api'
import type { ConfirmBody, SaveWatchBody, WatchlistResponse } from '@/features/investor/types'

export const investorKeys = {
  watchlist: ['investor', 'watchlist'] as const,
  sessions: ['investor', 'sessions'] as const,
  jobs: ['investor', 'jobs'] as const,
  thread: (listingId: string) => ['investor', 'thread', listingId] as const,
}

export function useWatchlist(enabled = true) {
  return useQuery({
    queryKey: investorKeys.watchlist,
    queryFn: getWatchlist,
    enabled,
  })
}

function rememberSaved(client: ReturnType<typeof useQueryClient>, listingId: string, saved: boolean) {
  client.setQueryData<WatchlistResponse>(investorKeys.watchlist, (current) => {
    const ids = current?.listing_ids ?? []
    const next = saved
      ? ids.includes(listingId) ? ids : [...ids, listingId]
      : ids.filter((id) => id !== listingId)
    return { listing_ids: next }
  })
}

export function useSaveWatch() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: SaveWatchBody) => saveWatchlist(body),
    onSuccess: (_data, body) => {
      rememberSaved(client, body.listing_id, true)
      void client.invalidateQueries({ queryKey: investorKeys.watchlist })
    },
  })
}

export function useRemoveWatch() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (listingId: string) => removeWatchlist(listingId),
    onSuccess: (_data, listingId) => {
      rememberSaved(client, listingId, false)
      void client.invalidateQueries({ queryKey: investorKeys.watchlist })
    },
  })
}

export function useInvestorAsk() {
  return useMutation({
    mutationFn: postAsk,
  })
}

export function useListingThread(listingId: string) {
  return useQuery({
    queryKey: investorKeys.thread(listingId),
    queryFn: () => openListingThread(listingId),
    enabled: listingId.length > 0,
  })
}

export function useSessions() {
  return useQuery({
    queryKey: investorKeys.sessions,
    queryFn: listSessions,
  })
}

export function useConfirmCard(sessionId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: ConfirmBody) => confirmSession(sessionId, body),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: investorKeys.sessions })
    },
  })
}

export function useJobs() {
  return useQuery({
    queryKey: investorKeys.jobs,
    queryFn: listJobs,
  })
}

export function useStartListingBatch() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: startListingBatch,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: investorKeys.jobs })
    },
  })
}

export function useStartShortlistCompare() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: startShortlistCompare,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: investorKeys.jobs })
    },
  })
}