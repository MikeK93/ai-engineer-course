import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

import { ApiError, apiJson } from '@/api/client'
import { EmptyState } from '@/components/desk/EmptyState'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { Skeleton } from '@/components/ui/skeleton'
import { buttonVariants } from '@/components/ui/button'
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
import { listingQueryKey } from '@/features/guest/queries'
import type { PublicListing } from '@/features/guest/types'
import { useWatchlist } from '@/features/investor/queries'
import { cn } from '@/lib/utils'

export function WatchlistPage() {
  const { data, isPending, isError, error } = useWatchlist()
  const ids = [...new Set(data?.listing_ids ?? [])]

  return (
    <div className="flex flex-col">
      <div className="page-head">
        <PageTitle>Watchlist</PageTitle>
        <p className="page-lede">Listings you have saved. One row per listing.</p>
      </div>
      {isPending ? <TableSkeleton columns={4} /> : null}
      {isError ? <ErrorState message={humanizeError(error)} /> : null}
      {data && ids.length === 0 ? (
        <EmptyState message="No saved listings." />
      ) : null}
      {ids.length > 0 ? (
        <div className="flex flex-col gap-3">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Listing</TableHead>
                <TableHead className="text-right">Price</TableHead>
                <TableHead className="text-right">Cap rate</TableHead>
                <TableHead className="text-right"> </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {ids.map((id) => (
                <WatchRow key={id} id={id} />
              ))}
            </TableBody>
          </Table>
        </div>
      ) : null}
    </div>
  )
}

function WatchRow({ id }: { id: string }) {
  const query = useQuery({
    queryKey: listingQueryKey(id),
    queryFn: () =>
      apiJson<PublicListing>(`/listings/${encodeURIComponent(id)}`),
    retry: false,
  })

  if (query.isPending) {
    return (
      <TableRow>
        <TableCell>
          <Skeleton className="h-4 w-48 max-w-full" />
        </TableCell>
        <TableCell>
          <Skeleton className="ml-auto h-4 w-16" />
        </TableCell>
        <TableCell>
          <Skeleton className="ml-auto h-4 w-12" />
        </TableCell>
        <TableCell>
          <Skeleton card className="ml-auto h-9 w-28" />
        </TableCell>
      </TableRow>
    )
  }

  if (query.isError) {
    const missing = query.error instanceof ApiError && query.error.status === 404
    if (missing) {
      return (
        <TableRow>
          <TableCell colSpan={4}>
            <span className="text-sm text-muted-foreground">
              <span className="font-mono text-xs">{id}</span> is no longer in the
              catalog.
            </span>
          </TableCell>
        </TableRow>
      )
    }
    return (
      <TableRow>
        <TableCell colSpan={4}>
          <ErrorState message={humanizeError(query.error)} />
        </TableCell>
      </TableRow>
    )
  }

  if (!query.data) return null

  const listing = query.data
  return (
    <TableRow>
      <TableCell className="font-semibold">
        <Link to={`/listings/${encodeURIComponent(id)}`} className="font-semibold">
          {listing.address}
        </Link>
        <span className="font-normal text-muted-foreground">, {listing.city}</span>
      </TableCell>
      <TableCell className="text-right">{formatPrice(listing.price)}</TableCell>
      <TableCell className="text-right">{formatCapRate(listing.cap_rate)}</TableCell>
      <TableCell className="text-right">
        <Link
          className={cn(buttonVariants({ variant: 'outline', size: 'sm' }))}
          to={`/listings/${encodeURIComponent(id)}/thread`}
        >
          Open thread
        </Link>
      </TableCell>
    </TableRow>
  )
}
