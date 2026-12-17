import type { ReactNode } from 'react'

import { listingSchemaRows } from '@/components/desk/ListingSchemaSection'
import {
  formatAsOf,
  formatCapRate,
  formatNoi,
  formatPrice,
  formatSize,
} from '@/features/guest/format'
import type { PublicListing } from '@/features/guest/types'

export function ListingCard({
  listing,
  actions,
}: {
  listing: PublicListing
  actions?: ReactNode
}) {
  return (
    <article className="panel">
      <div className="mb-6 flex flex-col gap-1.5">
        <div>
          <span className="chip chip-ok">Published</span>
        </div>
        <h1 className="page-title mt-1.5">{listing.address}</h1>
        <span className="text-[15px] text-muted-foreground">{listing.city}</span>
      </div>
      <div className="grid grid-cols-3 gap-x-5 gap-y-6">
        <Metric label="Total price" value={formatPrice(listing.total_price ?? null)} />
        <Metric label="NOI" value={formatNoi(listing.noi)} />
        <Metric label="Cap rate" value={formatCapRate(listing.cap_rate)} />
        <Metric label="Size" value={formatSize(listing.size)} />
        <Metric label="As of" value={formatAsOf(listing.as_of)} />
        <Metric label="City" value={listing.city} />
      </div>
      <dl className="mt-6 grid grid-cols-2 gap-x-5 gap-y-4 border-t border-border pt-4 sm:grid-cols-3">
        {listingSchemaRows(listing).map((row) => (
          <div key={row.label} className="flex flex-col gap-1">
            <dt className="metric-label">{row.label}</dt>
            <dd className="text-sm">{row.value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-6 border-t border-border pt-4 text-[13px] leading-normal text-muted-foreground">
        This card was frozen when the broker published it. A listing that is
        missing or unpublished is not shown.
      </p>
      {actions ? <div className="mt-4 flex flex-col gap-3">{actions}</div> : null}
    </article>
  )
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="metric-label">{label}</span>
      <span className="price-xl">{value}</span>
    </div>
  )
}
