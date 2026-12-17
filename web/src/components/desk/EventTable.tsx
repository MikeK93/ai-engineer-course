import { Link } from 'react-router-dom'

import { StatusChip, outcomeTone } from '@/components/desk/StatusChip'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

export type GuardrailRow = {
  time: string
  kind: string
  listing_id?: string | null
  outcome: string
  question?: string
  session_id?: string | null
}

function formatTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString()
}

export function EventTable({
  events,
  showQuestion = false,
}: {
  events: GuardrailRow[]
  showQuestion?: boolean
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Time</TableHead>
          <TableHead>Kind</TableHead>
          <TableHead>Listing</TableHead>
          <TableHead>Outcome</TableHead>
          {showQuestion ? <TableHead>Question</TableHead> : null}
          {showQuestion ? <TableHead>Session</TableHead> : null}
        </TableRow>
      </TableHeader>
      <TableBody>
        {events.map((event, index) => (
          <TableRow key={`${event.time}-${event.kind}-${index}`}>
            <TableCell>{formatTime(event.time)}</TableCell>
            <TableCell>{event.kind}</TableCell>
            <TableCell className="font-mono text-xs">
              {event.listing_id || '—'}
            </TableCell>
            <TableCell>
              <StatusChip tone={outcomeTone(event.outcome)}>
                {event.outcome}
              </StatusChip>
            </TableCell>
            {showQuestion ? (
              <TableCell
                className="max-w-md whitespace-normal text-xs"
                data-testid="guardrail-question"
              >
                {event.question ?? '—'}
              </TableCell>
            ) : null}
            {showQuestion ? (
              <TableCell>
                {event.session_id ? (
                  <Link
                    to={`/admin/sessions/${event.session_id}`}
                    aria-label={event.session_id}
                    className="text-sm font-semibold"
                  >
                    Transcript
                  </Link>
                ) : (
                  '—'
                )}
              </TableCell>
            ) : null}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
