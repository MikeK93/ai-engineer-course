import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

import { EmptyState } from '@/components/desk/EmptyState'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { humanizeError } from '@/features/auth/access'
import { fetchEngagement, fetchListings } from '@/features/broker/api'
import { brokerKeys } from '@/features/broker/queryKeys'

export function EngagementPage() {
  const query = useQuery({
    queryKey: brokerKeys.engagement(),
    queryFn: async () => {
      const engagement = await fetchEngagement()
      const names: Record<string, string> = {}
      try {
        const listings = await fetchListings()
        for (const row of listings?.listings ?? []) {
          if (row.address) names[row.id] = row.address
        }
      } catch {
        // Counts still render with the listing id.
      }
      return { rows: engagement.listings, names }
    },
  })
  const rows = query.data?.rows ?? []

  return (
    <div className="flex flex-col">
      <div className="page-head">
        <PageTitle>Engagement</PageTitle>
        <p className="page-lede">
          Counts per listing. Investor names are not shown here.
        </p>
      </div>
      {query.isLoading ? <TableSkeleton columns={5} /> : null}
      {query.isError ? <ErrorState message={humanizeError(query.error)} /> : null}
      {!query.isLoading && rows.length === 0 ? (
        <EmptyState message="No engagement yet." />
      ) : null}
      {rows.length > 0 ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Listing</TableHead>
                <TableHead className="text-right">Saves</TableHead>
                <TableHead className="text-right">Threads</TableHead>
                <TableHead className="text-right">Detail requests</TableHead>
                <TableHead className="text-right">Offers</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => {
                const name = query.data?.names[row.listing_id]
                return (
                  <TableRow key={row.listing_id}>
                    <TableCell>
                      <Link
                        className="font-semibold text-foreground no-underline hover:text-foreground"
                        to={`/desk/listings/${row.listing_id}`}
                      >
                        {name ? <span className="mr-2">{name}</span> : null}
                        <span className="font-mono text-xs font-normal">{row.listing_id}</span>
                      </Link>
                    </TableCell>
                    <TableCell className="text-right">{row.saves}</TableCell>
                    <TableCell className="text-right">{row.threads}</TableCell>
                    <TableCell className="text-right">{row.requests}</TableCell>
                    <TableCell className="text-right">{row.offers}</TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
      ) : null}
    </div>
  )
}
