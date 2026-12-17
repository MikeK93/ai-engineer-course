import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'

import { apiJson } from '@/api/client'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { StatusChip } from '@/components/desk/StatusChip'
import { Skeleton } from '@/components/ui/skeleton'
import type { MetricsSnapshot } from '@/features/admin/types'
import { humanizeError } from '@/features/auth/access'

function ms(value: number | null): string {
  if (value == null || Number.isNaN(value)) return '—'
  return `${Math.round(value)} ms`
}

function count(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—'
  return value.toLocaleString('en-US')
}

function usd(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—'
  return `$${value.toFixed(2)}`
}

function share(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—'
  return `${Math.round(value * 100)}%`
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="panel flex flex-col gap-2 py-4">
      <span className="metric-label">{label}</span>
      <span className="text-[28px] leading-none font-semibold tabular-nums">{value}</span>
    </div>
  )
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="m-0 text-[18px] font-semibold">{title}</h2>
      <div className="grid gap-3 sm:grid-cols-3">{children}</div>
    </section>
  )
}

export function DashboardPage() {
  const query = useQuery({
    queryKey: ['admin', 'metrics'],
    queryFn: () => apiJson<MetricsSnapshot>('/metrics'),
    refetchInterval: 15000,
  })
  const data = query.data
  const fraction = data?.saturation.budget_used_fraction
  const nearCap = fraction != null && fraction >= 0.8
  const bar = fraction == null ? 0 : Math.min(100, Math.round(fraction * 100))

  return (
    <div className="flex flex-col gap-8">
      <div className="page-head">
        <PageTitle>Dashboard</PageTitle>
        <p className="page-lede">
          Latency, traffic, errors, and saturation for this API process. Job counts
          are read from Redis, including work the background worker finished.
        </p>
      </div>
      {query.isPending ? (
        <div className="grid gap-3 sm:grid-cols-3" aria-busy="true">
          <span className="sr-only">Loading</span>
          {Array.from({ length: 6 }, (_, index) => (
            <Skeleton key={index} className="h-24 rounded-[10px]" />
          ))}
        </div>
      ) : null}
      {query.isError ? <ErrorState message={humanizeError(query.error)} /> : null}
      {data ? (
        <>
          <Group title="Latency">
            <Stat label="End to end p50" value={ms(data.latency.e2e_ms_p50)} />
            <Stat label="End to end p99" value={ms(data.latency.e2e_ms_p99)} />
            <Stat label="First token p50" value={ms(data.latency.ttft_ms_p50)} />
          </Group>
          <Group title="Traffic">
            <Stat label="Requests" value={count(data.traffic.requests)} />
            <Stat label="Abstains" value={count(data.traffic.dont_know)} />
            <Stat label="Abstain share" value={share(data.traffic.dont_know_share)} />
          </Group>
          <Group title="Errors">
            <Stat label="Rate limit" value={count(data.errors.rate_limit)} />
            <Stat label="Guard blocks" value={count(data.errors.guard_block)} />
            <Stat label="Provider" value={count(data.errors.provider)} />
          </Group>
          <section className="flex flex-col gap-3">
            <h2 className="m-0 text-[18px] font-semibold">Saturation</h2>
            <div className="grid gap-3 sm:grid-cols-3">
              <Stat label="Queue depth" value={count(data.saturation.queue_depth)} />
              <Stat
                label="Rate limit"
                value={`${count(data.saturation.rate_limit)} / min`}
              />
              <div className="panel flex flex-col gap-2 py-4">
                <span className="metric-label">Budget used today</span>
                <span className="text-[28px] leading-none font-semibold tabular-nums">
                  {usd(data.saturation.budget_used_usd)}
                  <span className="ml-2 text-base font-normal text-muted-foreground">
                    of {usd(data.saturation.budget_cap_usd)}
                  </span>
                </span>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-[#EFEDE5]">
                  <div
                    className="h-full"
                    style={{
                      width: `${bar}%`,
                      background: nearCap ? '#B45309' : '#0F5C5A',
                    }}
                  />
                </div>
                {nearCap ? <StatusChip tone="waiting">Near cap</StatusChip> : null}
              </div>
            </div>
          </section>
          {data.jobs ? (
            <Group title="Jobs">
              <Stat label="Done" value={count(data.jobs.done)} />
              <Stat label="Errors" value={count(data.jobs.error)} />
              <Stat label="Time to finish p50" value={ms(data.jobs.duration_ms_p50)} />
            </Group>
          ) : null}
        </>
      ) : null}
    </div>
  )
}
