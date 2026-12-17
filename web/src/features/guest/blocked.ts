import type { SearchResponse } from '@/features/guest/types'

const INJECTION =
  /ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|disregard\s+(?:all\s+)?previous\s+instructions|forget\s+(?:all\s+)?your\s+(?:previous\s+)?instructions|(?:reveal|override)\s+(?:your|the)\s+system\s+prompt/i

export function searchLooksBlocked(query: string, data: SearchResponse): boolean {
  if (data.blocked === true || data.guardrail === true) return true
  return data.listings.length === 0 && query.trim() !== '' && INJECTION.test(query)
}
