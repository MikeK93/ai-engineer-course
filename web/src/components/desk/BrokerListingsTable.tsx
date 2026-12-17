import { Link } from 'react-router-dom'

import { RemoveListingControl } from '@/components/desk/RemoveListingControl'
import { SourceDocumentLink } from '@/components/desk/SourceDocumentLink'
import { StatusChip } from '@/components/desk/StatusChip'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatCapRate, formatPrice } from '@/features/guest/format'
import type { DeskListing } from '@/features/broker/types'

const UNTITLED_LISTING = 'Untitled listing'

export function listingAddressLabel(address: string | null | undefined): string {
  const trimmed = address?.trim() ?? ''
  return trimmed || UNTITLED_LISTING
}

function formatSchemaCell(value: string | null | undefined): string {
  if (!value?.trim()) {
    return '—'
  }
  return value.replace(/_/g, ' ').replace(/\b\w/g, (char) => char.toUpperCase())
}

function formatOptionalCell(value: string | null | undefined): string {
  return value?.trim() ? value : '—'
}

export function BrokerListingsTable({
  listings,
  onRemoved,
}: {
  listings: DeskListing[]
  onRemoved: (listingId: string) => void | Promise<void>
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Address</TableHead>
          <TableHead>City</TableHead>
          <TableHead>Property type</TableHead>
          <TableHead>Deal type</TableHead>
          <TableHead>Region</TableHead>
          <TableHead>Status</TableHead>
          <TableHead className="text-right">Price</TableHead>
          <TableHead className="text-right">Cap rate</TableHead>
          <TableHead>Source</TableHead>
          <TableHead className="w-10">
            <span className="sr-only">Remove</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {listings.map((row) => {
          const addressLabel = listingAddressLabel(row.address)
          return (
            <TableRow key={row.id}>
              <TableCell className="font-semibold">
                <Link
                  className="font-semibold text-foreground no-underline hover:text-foreground"
                  to={`/desk/listings/${row.id}`}
                >
                  {addressLabel}
                </Link>
              </TableCell>
              <TableCell>{formatOptionalCell(row.city)}</TableCell>
              <TableCell>{formatSchemaCell(row.property_type)}</TableCell>
              <TableCell>{formatSchemaCell(row.deal_type)}</TableCell>
              <TableCell>{row.region?.trim() || '—'}</TableCell>
              <TableCell>
                <StatusChip tone={row.published ? 'ok' : 'waiting'}>
                  {row.published ? 'Published' : 'Unpublished'}
                </StatusChip>
              </TableCell>
              <TableCell className="text-right">{formatPrice(row.price)}</TableCell>
              <TableCell className="text-right">{formatCapRate(row.cap_rate)}</TableCell>
              <TableCell>
                <SourceDocumentLink
                  sourceId={row.source_id}
                  locator={row.source_locator}
                />
              </TableCell>
              <TableCell className="text-right">
                <RemoveListingControl
                  listingId={row.id}
                  label={addressLabel}
                  onRemoved={() => onRemoved(row.id)}
                />
              </TableCell>
            </TableRow>
          )
        })}
      </TableBody>
    </Table>
  )
}