import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { ErrorState } from '@/components/desk/ErrorState'
import { GuardrailNotice } from '@/components/desk/GuardrailNotice'
import { CatalogSkeleton } from '@/components/desk/pageSkeletons'
import { Button, buttonVariants } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { searchLooksBlocked } from '@/features/guest/blocked'
import {
  formatAsOf,
  formatCapRate,
  formatNoi,
  formatPrice,
  formatSize,
} from '@/features/guest/format'
import { useCatalogSearch } from '@/features/guest/queries'
import type { PublicListing, SearchResponse } from '@/features/guest/types'
import { humanizeError } from '@/features/auth/access'
import { cn } from '@/lib/utils'
import heroPhoto from '@/assets/start-hero.jpg'

const TRY = 'Tacoma, under $5M, cap rate 6%+'

type Filters = {
  city: string
  pmax: string
  cr: string
  sz: string
}

const EMPTY_FILTERS: Filters = { city: '', pmax: '', cr: '', sz: '' }
const CITY_MAX = 80
const CAP_RATE_MAX = 100
const PRICE_MAX = 10_000_000_000
const QUERY_MAX = 200

function keepDecimal(value: string): string {
  const cleaned = value.replace(/[^\d.]/g, '')
  const dot = cleaned.indexOf('.')
  if (dot < 0) return cleaned
  return cleaned.slice(0, dot + 1) + cleaned.slice(dot + 1).replaceAll('.', '')
}

function aboveCap(value: string, max: number): boolean {
  if (value === '' || value === '.') return false
  const [whole, frac = ''] = value.split('.')
  const digits = whole.replace(/^0+/, '') || '0'
  const limit = String(max)
  if (digits.length !== limit.length) return digits.length > limit.length
  if (digits !== limit) return digits > limit
  return /[1-9]/.test(frac)
}

function keepDigits(value: string): string {
  return value.replace(/\D/g, '')
}

export function SearchPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const q = searchParams.get('q') ?? ''
  const [draft, setDraft] = useState(q)
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS)
  const { data, isPending, isError, error } = useCatalogSearch(q)

  useEffect(() => {
    setDraft(q)
  }, [q])

  function submitQuery(next: string) {
    const trimmed = next.trim()
    if (trimmed) setSearchParams({ q: trimmed })
    else setSearchParams({})
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    submitQuery(composeQuery(draft, filters))
  }

  function clearSearch() {
    setDraft('')
    setFilters(EMPTY_FILTERS)
    setSearchParams({})
  }

  const submitted = q.trim().length > 0
  const blocked = data ? searchLooksBlocked(q, data) : false
  const listings = data?.listings ?? []
  const showEmpty = Boolean(data) && listings.length === 0 && !blocked && !isError
  const showHero = !submitted

  if (showHero) {
    return (
      <div className="search-hero -mx-6 -mt-8 -mb-14 flex min-h-[calc(100svh-60px)] flex-col items-center justify-center gap-5 px-6 py-10 text-center">
        <div
          className="ambient-photo"
          style={{ backgroundImage: `url(${heroPhoto})` }}
          aria-hidden
        />
        <div className="ambient-wash" aria-hidden />
        <h1 className="relative z-10 m-0 text-[40px] font-semibold tracking-[-0.02em]">
          Start your search
        </h1>
        <p className="relative z-10 m-0 max-w-[560px] text-base leading-normal text-muted-foreground">
          Search turns your words into filters on published listings. A question
          with a citation, or an abstain, starts in Sessions.
        </p>
        <div className="relative z-10 w-full max-w-[720px]">
          <SearchForm
            draft={draft}
            onDraft={setDraft}
            onSubmit={onSubmit}
            hero
          />
        </div>
        <div className="relative z-10 flex flex-wrap items-center justify-center gap-2">
          <span className="text-[13px] text-muted-foreground">Try</span>
          <button
            type="button"
            className="min-h-11 cursor-pointer rounded-full border border-border bg-card px-3.5 font-[inherit] text-sm text-foreground"
            onClick={() => {
              setDraft(TRY)
              submitQuery(TRY)
            }}
          >
            {TRY}
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-4 pt-6">
      <SearchForm
        draft={draft}
        onDraft={setDraft}
        onSubmit={onSubmit}
        onClear={q ? clearSearch : undefined}
      />
      <AppliedFilters filters={data?.filters} />
      <FilterPanel
        filters={filters}
        onChange={(key, value) => setFilters((prev) => ({ ...prev, [key]: value }))}
        onClear={clearSearch}
      />
      {data ? (
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <span className="text-sm text-muted-foreground">{countLabel(listings.length)}</span>
        </div>
      ) : null}
      {submitted && isPending ? <CatalogSkeleton /> : null}
      {isError ? <ErrorState message={humanizeError(error)} /> : null}
      {blocked ? <GuardrailNotice /> : null}
      {showEmpty ? (
        <CatalogEmpty
          title={q ? 'No matches' : 'No published listings'}
          message={
            q
              ? `Nothing published matches “${q}”.`
              : 'The catalog is empty.'
          }
          onClear={q ? clearSearch : undefined}
        />
      ) : null}
      {listings.length > 0 ? (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(340px,1fr))] gap-4">
          {listings.map((row) => (
            <CatalogCard key={row.id} row={row} />
          ))}
        </div>
      ) : null}
      {listings.length > 0 ? (
        <p className="m-0 text-[13px] leading-normal text-muted-foreground">
          The same street address can appear twice when two brokers each own a
          listing. Search narrows the catalog; it does not ask the agent anything.
          To ask a question, open Sessions.
        </p>
      ) : null}
    </div>
  )
}

function composeQuery(draft: string, filters: Filters): string {
  const parts = [draft.trim()]
  if (filters.city.trim()) parts.push(`city ${filters.city.trim()}`)
  if (filters.pmax.trim()) parts.push(`max price ${filters.pmax.trim()}`)
  if (filters.cr.trim()) parts.push(`min cap rate ${filters.cr.trim()}%`)
  if (filters.sz.trim()) parts.push(`min size ${filters.sz.trim()}`)
  return parts.filter(Boolean).join(' ')
}

function SearchForm({
  draft,
  onDraft,
  onSubmit,
  onClear,
  hero = false,
}: {
  draft: string
  onDraft: (value: string) => void
  onSubmit: (event: FormEvent<HTMLFormElement>) => void
  onClear?: () => void
  hero?: boolean
}) {
  const remaining = Math.max(0, QUERY_MAX - draft.length)
  const query = (
    <Input
      id={hero ? 'q' : 'q2'}
      name="q"
      placeholder={hero ? 'e.g. Tacoma, under $5M, cap rate 6%+' : undefined}
      value={draft}
      maxLength={hero ? undefined : QUERY_MAX}
      onChange={(event) =>
        onDraft(hero ? event.target.value : event.target.value.slice(0, QUERY_MAX))
      }
      aria-label="Search query"
      className={cn(
        'min-w-0 bg-card',
        hero
          ? 'h-14 flex-1 basis-[380px] rounded-[10px] px-[18px] text-[17px]'
          : 'h-12 w-full rounded-[10px] pl-4 pr-12 text-base',
      )}
    />
  )
  return (
    <form
      onSubmit={onSubmit}
      className={cn(
        'flex w-full flex-wrap gap-2.5',
        hero && 'max-w-[720px] justify-center',
      )}
    >
      <label htmlFor={hero ? 'q' : 'q2'} className="sr-only">
        Search the catalog
      </label>
      {hero ? (
        query
      ) : (
        <div className="relative min-w-0 flex-1 basis-[360px]">
          {query}
          <span
            className={cn(
              'pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-[12px] tabular-nums',
              remaining <= 20 ? 'text-[#3c4248]' : 'text-muted-foreground',
            )}
          >
            {remaining}
          </span>
        </div>
      )}
      <Button type="submit" size={hero ? 'lg' : 'default'}>
        Search
      </Button>
      <Link
        to={
          draft.trim()
            ? `/sessions?q=${encodeURIComponent(draft.trim())}`
            : '/sessions'
        }
        className={cn(buttonVariants({ variant: 'outline', size: hero ? 'lg' : 'default' }))}
      >
        Ask
      </Link>
      {onClear ? (
        <Button type="button" variant="outline" onClick={onClear}>
          New search
        </Button>
      ) : null}
    </form>
  )
}

const FILTER_LABELS: Record<string, string> = {
  city: 'City',
  address: 'Address',
  price: 'Price',
  noi: 'NOI',
  cap_rate: 'Cap rate',
  size: 'Size',
  as_of: 'As of',
}

const BOUND_CHIPS: Record<string, [string, (value: number) => string]> = {
  max_price: ['Price max', formatPrice],
  min_price: ['Price min', formatPrice],
  max_noi: ['NOI max', formatNoi],
  min_noi: ['NOI min', formatNoi],
  max_cap_rate: ['Cap rate max', formatCapRate],
  min_cap_rate: ['Cap rate min', formatCapRate],
  max_size: ['Size max', formatSize],
  min_size: ['Size min', formatSize],
  max_total_price: ['Total price max', formatPrice],
  min_total_price: ['Total price min', formatPrice],
  max_size_sqft: ['Size sqft max', formatSize],
  min_size_sqft: ['Size sqft min', formatSize],
}

function appliedChip(key: string, value: string | number | null): string | null {
  if (value == null || value === '') return null
  const bound = BOUND_CHIPS[key]
  if (bound && typeof value === 'number') return `${bound[0]} ${bound[1](value)}`
  const label = FILTER_LABELS[key]
  if (label == null) return null
  if (typeof value === 'number') {
    if (key === 'price') return `${label} ${formatPrice(value)}`
    if (key === 'noi') return `${label} ${formatNoi(value)}`
    if (key === 'cap_rate') return `${label} ${formatCapRate(value)}`
    if (key === 'size') return `${label} ${formatSize(value)}`
  }
  return `${label} ${value}`
}

function AppliedFilters({ filters }: { filters: SearchResponse['filters'] }) {
  if (!filters) return null
  const chips = Object.entries(filters)
    .map(([key, value]) => appliedChip(key, value))
    .filter((chip): chip is string => Boolean(chip))
  if (chips.length === 0) return null
  return (
    <section
      aria-label="Applied filters"
      className="flex flex-wrap items-center gap-2 rounded-[10px] border border-border bg-card px-[18px] py-3"
    >
      {chips.map((chip) => (
        <span key={chip} className="filter-chip">
          {chip}
        </span>
      ))}
    </section>
  )
}

function FilterPanel({
  filters,
  onChange,
  onClear,
}: {
  filters: Filters
  onChange: (key: keyof Filters, value: string) => void
  onClear: () => void
}) {
  const chips = [
    filters.city && `City ${filters.city}`,
    filters.pmax && `Price max ${filters.pmax}`,
    filters.cr && `Cap rate min ${filters.cr}`,
    filters.sz && `Size min ${filters.sz}`,
  ].filter((chip): chip is string => Boolean(chip))

  return (
    <section
      aria-label="Search filters"
      className="flex flex-col gap-3 rounded-[10px] border border-border bg-card px-[18px] py-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[13px] font-semibold">Filters from your search</span>
        {chips.map((chip) => (
          <span key={chip} className="filter-chip">
            {chip}
          </span>
        ))}
        {chips.length === 0 ? (
          <span className="text-[13px] text-muted-foreground">
            Add a field below, then search again
          </span>
        ) : null}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <FilterField
          id="fc"
          label="City"
          placeholder="Any city"
          value={filters.city}
          maxLength={CITY_MAX}
          onChange={(value) => onChange('city', value)}
        />
        <FilterField
          id="fp"
          label="Price max"
          placeholder="$"
          value={filters.pmax}
          numeric="decimal"
          maxValue={PRICE_MAX}
          onChange={(value) => onChange('pmax', value)}
        />
        <FilterField
          id="fr"
          label="Cap rate min"
          placeholder="%"
          value={filters.cr}
          numeric="decimal"
          maxValue={CAP_RATE_MAX}
          onChange={(value) => onChange('cr', value)}
        />
        <FilterField
          id="fs"
          label="Size min"
          placeholder="sq ft"
          value={filters.sz}
          numeric="digits"
          onChange={(value) => onChange('sz', value)}
        />
        <Button type="button" variant="outline" onClick={onClear}>
          Clear filters
        </Button>
      </div>
    </section>
  )
}

function FilterField({
  id,
  label,
  placeholder,
  value,
  onChange,
  numeric,
  maxLength,
  maxValue,
}: {
  id: string
  label: string
  placeholder: string
  value: string
  onChange: (value: string) => void
  numeric?: 'decimal' | 'digits'
  maxLength?: number
  maxValue?: number
}) {
  function constrain(raw: string): string {
    if (numeric === 'decimal') {
      const next = keepDecimal(raw)
      if (maxValue !== undefined && aboveCap(next, maxValue)) return value
      return next
    }
    if (numeric === 'digits') return keepDigits(raw)
    return maxLength === undefined ? raw : raw.slice(0, maxLength)
  }

  return (
    <div className="flex min-w-0 flex-1 basis-[150px] flex-col gap-1">
      <label htmlFor={id} className="text-xs font-semibold text-muted-foreground">
        {label}
      </label>
      <Input
        id={id}
        value={value}
        placeholder={placeholder}
        maxLength={maxLength}
        onChange={(event) => onChange(constrain(event.target.value))}
      />
    </div>
  )
}

function countLabel(count: number): string {
  return count === 1 ? '1 listing' : `${count} listings`
}

function CatalogEmpty({
  title,
  message,
  onClear,
}: {
  title: string
  message: string
  onClear?: () => void
}) {
  return (
    <div className="px-6 py-8 text-center">
      <h2 className="text-[15px] font-medium text-foreground">{title}</h2>
      <p className="mt-1 text-[15px] text-muted-foreground">{message}</p>
      {onClear ? (
        <Button type="button" className="mt-4" variant="outline" onClick={onClear}>
          Clear search
        </Button>
      ) : null}
    </div>
  )
}

function CatalogCard({ row }: { row: PublicListing }) {
  return (
    <article className="flex flex-col gap-3.5 rounded-[10px] border border-border bg-card p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="m-0 text-lg font-semibold">
          <Link to={`/listings/${row.id}`} className="text-foreground no-underline hover:text-foreground">
            {row.address}
          </Link>
        </h2>
        <span className="text-[13px] text-muted-foreground">{row.city}</span>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Metric label="Price" value={formatPrice(row.price)} large />
        <Metric label="Cap rate" value={formatCapRate(row.cap_rate)} large />
        <Metric label="NOI" value={formatNoi(row.noi)} />
        <Metric label="Size" value={formatSize(row.size)} />
      </div>
      <div className="flex items-center justify-between border-t border-border pt-3">
        <span className="text-[13px] text-muted-foreground">
          As of {formatAsOf(row.as_of)}
        </span>
        <Link
          to={`/listings/${row.id}`}
          className="inline-flex min-h-11 items-center text-sm font-semibold"
        >
          View listing
        </Link>
      </div>
    </article>
  )
}

function Metric({
  label,
  value,
  large = false,
}: {
  label: string
  value: string
  large?: boolean
}) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="metric-label">{label}</span>
      <span className={large ? 'text-xl font-semibold tabular-nums' : 'text-[15px] tabular-nums'}>
        {value}
      </span>
    </div>
  )
}
