import { formatPrice, formatSize } from '@/features/guest/format'
import type { DeskListing } from '@/features/broker/types'

type SchemaKey =
  | 'name'
  | 'deal_type'
  | 'property_type'
  | 'type_other'
  | 'total_price'
  | 'size_sqft'
  | 'condition'
  | 'region'
  | 'postal_code'
  | 'amenities'
  | 'seller'

const ROWS: { key: SchemaKey; label: string }[] = [
  { key: 'name', label: 'Name' },
  { key: 'deal_type', label: 'Deal type' },
  { key: 'property_type', label: 'Property type' },
  { key: 'type_other', label: 'Type detail' },
  { key: 'total_price', label: 'Total price' },
  { key: 'size_sqft', label: 'Lot size' },
  { key: 'condition', label: 'Condition' },
  { key: 'region', label: 'Region' },
  { key: 'postal_code', label: 'Postal code' },
  { key: 'amenities', label: 'Amenities' },
  { key: 'seller', label: 'Seller' },
]

function hasValue(value: string | number | null | undefined): boolean {
  if (value === null || value === undefined) {
    return false
  }
  if (typeof value === 'string') {
    return value.trim().length > 0
  }
  return true
}

function formatText(value: string): string {
  return value
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (char) => char.toUpperCase())
}

const EMPTY = '—'

function displayValue(key: SchemaKey, listing: Partial<Record<SchemaKey, string | number | null>>): string {
  const raw = listing[key]
  if (!hasValue(raw)) {
    return EMPTY
  }
  if (key === 'total_price') {
    return formatPrice(raw as number)
  }
  if (key === 'size_sqft') {
    return formatSize(raw as number)
  }
  if (
    key === 'deal_type' ||
    key === 'property_type' ||
    key === 'condition'
  ) {
    return formatText(String(raw))
  }
  return String(raw)
}

export function listingSchemaRows(
  listing: Partial<Record<SchemaKey, string | number | null>>,
) {
  return ROWS.map((row) => ({
    label: row.label,
    value: displayValue(row.key, listing),
  }))
}

export function ListingSchemaSection({ listing }: { listing: DeskListing }) {
  const rows = listingSchemaRows(listing)
  return (
    <section className="panel">
      <h2 className="m-0 mb-3.5 text-base font-semibold">Schema</h2>
      <p className="m-0 mb-3.5 text-[13px] leading-normal text-muted-foreground">
        Read only. Filled by extraction when you add a source.
      </p>
      <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
        {rows.map((row) => (
          <div key={row.label}>
            <dt className="metric-label">{row.label}</dt>
            <dd className="mt-1 text-sm">{row.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}