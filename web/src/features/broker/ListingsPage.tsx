import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

import { EmptyState } from '@/components/desk/EmptyState'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { buttonVariants } from '@/components/ui/button'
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
import { formatCapRate, formatPrice } from '@/features/guest/format'
import { fetchListings } from '@/features/broker/api'
import { brokerKeys } from '@/features/broker/queryKeys'

export function ListingsPage() {
  const query = useQuery({
    queryKey: brokerKeys.listings(),
    queryFn: fetchListings,
  })
  const listings = query.data?.listings ?? []

  return (
    <div className="flex flex-col">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="page-head">
          <PageTitle>Your listings</PageTitle>
          <p className="page-lede">
            Published and unpublished. Extraction adds listings here; the catalog
            changes only when you publish.
          </p>
        </div>
        <Link to="/desk/sources" className={buttonVariants()}>
          Add a source
        </Link>
      </div>
      {query.isLoading ? <TableSkeleton columns={6} /> : null}
      {query.isError ? <ErrorState message={humanizeError(query.error)} /> : null}
      {!query.isLoading && listings.length === 0 ? (
        <EmptyState message="No listings yet. Submit a source to extract properties." />
      ) : null}
      {listings.length > 0 ? (
        <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Address</TableHead>
                <TableHead>City</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Price</TableHead>
                <TableHead className="text-right">Cap rate</TableHead>
                <TableHead>Source</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {listings.map((row) => (
                <TableRow key={row.id}>
                  <TableCell className="font-semibold">
                    <Link
                      className="font-semibold text-foreground no-underline hover:text-foreground"
                      to={`/desk/listings/${row.id}`}
                    >
                      {row.address}
                    </Link>
                  </TableCell>
                  <TableCell>{row.city}</TableCell>
                  <TableCell>
                    <StatusChip tone={row.published ? 'ok' : 'waiting'}>
                      {row.published ? 'Published' : 'Unpublished'}
                    </StatusChip>
                  </TableCell>
                  <TableCell className="text-right">{formatPrice(row.price)}</TableCell>
                  <TableCell className="text-right">{formatCapRate(row.cap_rate)}</TableCell>
                  <TableCell>{row.source_id}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
      ) : null}
    </div>
  )
}
