import { Link } from 'react-router-dom'

import { EmptyState } from '@/components/desk/EmptyState'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { StatusChip } from '@/components/desk/StatusChip'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { humanizeError } from '@/features/auth/access'
import { AskPage } from '@/features/investor/AskPage'
import { useSessions } from '@/features/investor/queries'
import { listingForSession } from '@/features/investor/threadMemory'

export function SessionsPage() {
  const { data, isPending, isError, error } = useSessions()
  const rows = (data?.sessions ?? []).filter((row) => row.name && !row.ask)

  return (
    <div className="flex flex-col">
      <div className="page-head">
        <PageTitle>Sessions</PageTitle>
        <p className="page-lede">
          Start a session that is not tied to one listing. Listing threads you
          have opened are listed below.
        </p>
      </div>
      <AskPage />
      <div className="mt-8">
        {isPending ? <TableSkeleton columns={2} /> : null}
        {isError ? <ErrorState message={humanizeError(error)} /> : null}
        {data && rows.length === 0 ? (
          <EmptyState message="No listing threads yet." />
        ) : null}
        {rows.length > 0 ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Listing</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => {
                // shortcut: GET /sessions omits listing_id, so the name links when this browser opened the thread or the payload includes it.
                const listingId = row.listing_id || listingForSession(row.session_id)
                return (
                  <TableRow key={row.session_id}>
                    <TableCell>
                      {listingId ? (
                        <Link
                          className="font-medium text-foreground hover:underline"
                          to={`/listings/${encodeURIComponent(listingId)}/thread`}
                        >
                          {row.name}
                        </Link>
                      ) : (
                        row.name
                      )}
                    </TableCell>
                    <TableCell>
                      {row.waiting ? (
                        <StatusChip tone="waiting">waiting</StatusChip>
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        ) : null}
      </div>
    </div>
  )
}
