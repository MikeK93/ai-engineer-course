import { apiUrl } from '@/api/client'

export function sourceDocumentUrl(sourceId: string): string {
  return apiUrl(`/sources/${encodeURIComponent(sourceId)}/document`)
}