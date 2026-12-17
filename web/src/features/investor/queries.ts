import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  confirmSession,
  getWatchlist,
  listJobs,
  listSessions,
  openAskThread,
  openListingThread,
  postAsk,
  saveWatchlist,
  startListingBatch,
  startShortlistCompare,
} from '@/features/investor/api'
import type { ConfirmBody, SaveWatchBody } from '@/features/investor/types'

export const investorKeys = {
  watchlist: ['investor', 'watchlist'] as const,
  sessions: ['investor', 'sessions'] as const,
  jobs: ['investor', 'jobs'] as const,
  thread: (listingId: string) => ['investor', 'thread', listingId] as const,
}

export function useWatchlist() {
  return useQuery({
    queryKey: investorKeys.watchlist,
    queryFn: getWatchlist,
  })
}

export function useSaveWatch() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: SaveWatchBody) => saveWatchlist(body),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: investorKeys.watchlist })
    },
  })
}

export function useInvestorAsk() {
  return useMutation({
    mutationFn: postAsk,
  })
}

export function useAskThread() {
  return useQuery({
    queryKey: ['investor', 'ask-thread'],
    queryFn: openAskThread,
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