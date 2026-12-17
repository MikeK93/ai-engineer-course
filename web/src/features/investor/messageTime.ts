import { formatToolTime } from '@/features/investor/sse'

/** HH:MM:SS in local time, matching live tool rows. */
export function formatMessageClock(iso: string): string {
  const when = new Date(iso)
  if (Number.isNaN(when.getTime())) return ''
  return formatToolTime(when)
}