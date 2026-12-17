const LABELS: Record<string, string> = {
  price: 'Price',
  noi: 'NOI',
  cap_rate: 'Cap rate',
  size: 'Size',
  as_of: 'As of',
  address: 'Address',
  city: 'City',
}

export function CatalogFilters({
  filters,
}: {
  filters?: Record<string, string | number | null | undefined>
}) {
  const entries = Object.entries(filters ?? {}).filter(
    (entry): entry is [string, string | number] =>
      entry[1] !== null && entry[1] !== undefined && entry[1] !== '',
  )
  if (entries.length === 0) return null
  return (
    <ul className="flex flex-wrap gap-2" aria-label="Filters">
      {entries.map(([key, value]) => (
        <li key={key} className="chip chip-slate">
          {LABELS[key] ?? key} {String(value)}
        </li>
      ))}
    </ul>
  )
}
