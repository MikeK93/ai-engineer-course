import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

import { BrokerListingsTable } from '@/components/desk/BrokerListingsTable'
import { EmptyState } from '@/components/desk/EmptyState'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { buttonVariants } from '@/components/ui/button'
import { humanizeError } from '@/features/auth/access'
import { fetchListings } from '@/features/broker/api'
import { brokerKeys } from '@/features/broker/queryKeys'

export function ListingsPage() {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: brokerKeys.listings(),
    queryFn: fetchListings,
  })
  const listings = query.data?.listings ?? []

  const onRemoved = async () => {
    await queryClient.invalidateQueries({ queryKey: brokerKeys.listings() })
  }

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
      {query.isLoading ? <TableSkeleton columns={10} /> : null}
      {query.isError ? <ErrorState message={humanizeError(query.error)} /> : null}
      {!query.isLoading && listings.length === 0 ? (
        <EmptyState message="No listings yet. Submit a source to extract properties." />
      ) : null}
      {listings.length > 0 ? (
        <BrokerListingsTable listings={listings} onRemoved={onRemoved} />
      ) : null}
    </div>
  )
}