import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

import { apiJson } from '@/api/client'
import { ErrorState } from '@/components/desk/ErrorState'
import { StatusChip, outcomeTone } from '@/components/desk/StatusChip'
import { Button } from '@/components/ui/button'
import { formatJobTime } from '@/features/admin/jobTime'
import { humanizeError } from '@/features/auth/access'
import { brokerKeys } from '@/features/broker/queryKeys'

export type JobCard = {
  id: string
  kind: string
  status?: string | null
  created?: string | null
  finished?: string | null
}

const BUCKETS = [
  {
    key: 'progress',
    label: 'In progress',
    empty: 'None in progress.',
    countClass: 'text-primary',
    match: (status: string) =>
      status === 'running' || status === 'needs_confirm' || status === 'needs_ocr',
  },
  {
    key: 'remaining',
    label: 'Remaining',
    empty: 'None remaining.',
    countClass: 'text-foreground',
    match: (status: string) => status === 'pending',
  },
  {
    key: 'failed',
    label: 'Failed',
    empty: 'None failed.',
    countClass: 'text-destructive',
    match: (status: string) => status === 'error',
  },
] as const

export function JobBuckets({
  jobs,
  hrefFor,
}: {
  jobs: JobCard[]
  hrefFor: (id: string) => string
}) {
  const queryClient = useQueryClient()
  const [gone, setGone] = useState<ReadonlySet<string>>(() => new Set())
  const [pendingId, setPendingId] = useState<string | null>(null)
  const drop = useMutation({
    mutationFn: (id: string) =>
      apiJson<void>(`/jobs/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    onSuccess: async (_data, id) => {
      setPendingId((current) => (current === id ? null : current))
      setGone((current) => {
        const next = new Set(current)
        next.add(id)
        return next
      })
      await queryClient.invalidateQueries({ queryKey: ['admin', 'jobs'] })
      await queryClient.invalidateQueries({ queryKey: brokerKeys.jobs() })
    },
  })
  const visible = jobs.filter((job) => !gone.has(job.id))

  return (
    <div className="mb-4 flex flex-col gap-2">
      {drop.isError ? <ErrorState message={humanizeError(drop.error)} /> : null}
      <div className="grid gap-2 lg:grid-cols-3">
        {BUCKETS.map((bucket) => {
          const rows = visible.filter((job) => bucket.match((job.status ?? '').toLowerCase()))
          return (
            <section
              key={bucket.key}
              aria-label={bucket.label}
              className="panel flex h-full flex-col gap-1.5 px-3! py-2!"
            >
              <div className="flex items-baseline justify-between gap-2">
                <h2 className="m-0 text-sm font-semibold">{bucket.label}</h2>
                <span
                  className={`text-xl leading-none font-semibold tabular-nums ${bucket.countClass}`}
                >
                  {rows.length}
                </span>
              </div>
              {rows.length === 0 ? (
                <p className="m-0 text-sm text-muted-foreground">{bucket.empty}</p>
              ) : (
                <ul className="m-0 flex list-none flex-col gap-1 p-0">
                  {rows.map((job) => {
                    const created = formatJobTime(job.created)
                    const finished = formatJobTime(job.finished)
                    const dropping = drop.isPending && drop.variables === job.id
                    return (
                      <li
                        key={job.id}
                        className="rounded-lg border border-border bg-background px-2 py-1"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <Link
                            className="min-w-0 break-all font-mono text-xs text-foreground no-underline hover:underline"
                            to={hrefFor(job.id)}
                          >
                            {job.id}
                          </Link>
                          {job.status ? (
                            <StatusChip tone={outcomeTone(job.status)}>{job.status}</StatusChip>
                          ) : null}
                        </div>
                        <div className="mt-0.5 flex items-center justify-between gap-2">
                          <p className="m-0 text-sm">{job.kind}</p>
                          {pendingId === job.id ? (
                            <span className="inline-flex shrink-0 items-center gap-1">
                              <span className="text-xs text-muted-foreground">Drop this job?</span>
                              <Button
                                type="button"
                                variant="ghost"
                                size="xs"
                                disabled={dropping}
                                onClick={() => setPendingId(null)}
                              >
                                Cancel
                              </Button>
                              <Button
                                type="button"
                                variant="destructive"
                                size="xs"
                                disabled={dropping}
                                onClick={() => drop.mutate(job.id)}
                              >
                                Confirm
                              </Button>
                            </span>
                          ) : (
                            <Button
                              type="button"
                              variant="ghost"
                              size="xs"
                              onClick={() => setPendingId(job.id)}
                            >
                              Drop
                            </Button>
                          )}
                        </div>
                        {created || finished ? (
                          <p className="mt-0.5 text-xs text-muted-foreground">
                            {created}
                            {finished ? ` · finished ${finished}` : null}
                          </p>
                        ) : null}
                      </li>
                    )
                  })}
                </ul>
              )}
            </section>
          )
        })}
      </div>
    </div>
  )
}
