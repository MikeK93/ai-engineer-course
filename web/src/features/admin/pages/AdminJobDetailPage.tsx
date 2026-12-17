import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { ApiError, apiJson, apiUrl } from '@/api/client'
import { ErrorState } from '@/components/desk/ErrorState'
import { AlreadyStored } from '@/components/desk/JobStatus'
import { alreadyStored } from '@/components/desk/jobTypes'
import { PageTitle } from '@/components/desk/PageTitle'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { StatusChip, outcomeTone } from '@/components/desk/StatusChip'
import { formatJobTime } from '@/features/admin/jobTime'
import type {
  AdminJobDetail,
  AdminJobEvent,
  AdminJobSource,
  AdminJobTool,
} from '@/features/admin/types'
import { Button } from '@/components/ui/button'
import { humanizeError } from '@/features/auth/access'

function resultText(result: unknown): string {
  if (typeof result === 'string') return result
  if (Array.isArray(result)) {
    return result
      .map((item) => {
        if (typeof item === 'string') return item
        if (item && typeof item === 'object') {
          const row = item as { answer?: unknown; error?: unknown }
          if (typeof row.answer === 'string' && row.answer) return row.answer
          if (typeof row.error === 'string' && row.error) return row.error
        }
        return JSON.stringify(item)
      })
      .join('\n\n')
  }
  return JSON.stringify(result, null, 2)
}

function SourceLink({ jobId, source }: { jobId: string; source: AdminJobSource }) {
  const external = source.kind === 'link' && /^https?:\/\//i.test(source.locator)
  if (!source.viewable) {
    return <span className="break-all">{source.locator}</span>
  }
  const href = external
    ? source.locator
    : apiUrl(`/admin/jobs/${encodeURIComponent(jobId)}/source`)
  return (
    <a href={href} target="_blank" rel="noreferrer" className="break-all">
      {source.locator}
    </a>
  )
}

function hasArguments(tool: AdminJobTool | null | undefined): tool is AdminJobTool {
  if (!tool) return false
  if (tool.name) return true
  return Boolean(tool.args && Object.keys(tool.args).length > 0)
}

export function AdminJobDetailPage() {
  const { jobId } = useParams<{ jobId: string }>()
  const queryClient = useQueryClient()
  const [ocrJobId, setOcrJobId] = useState<string | null>(null)
  const query = useQuery({
    queryKey: ['admin', 'jobs', jobId],
    enabled: Boolean(jobId),
    queryFn: () => apiJson<AdminJobDetail>(`/admin/jobs/${jobId}`),
    refetchInterval: (current) => {
      const status = current.state.data?.status
      if (!status || status === 'done' || status === 'error' || status === 'needs_ocr') {
        return false
      }
      return 4000
    },
  })
  const ocrJob = useQuery({
    queryKey: ['job-status', ocrJobId],
    enabled: Boolean(ocrJobId),
    queryFn: () => apiJson<{ status?: string; error?: string | null }>(
      `/jobs/${encodeURIComponent(ocrJobId ?? '')}`,
    ),
    refetchInterval: (current) => {
      const status = current.state.data?.status
      if (!status || status === 'done' || status === 'error') return false
      return 2000
    },
  })
  const retry = useMutation({
    mutationFn: () =>
      apiJson(`/jobs/${encodeURIComponent(jobId ?? '')}/retry`, { method: 'POST' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['admin', 'jobs', jobId] })
      void queryClient.invalidateQueries({ queryKey: ['admin', 'jobs'] })
    },
  })
  const runOcr = useMutation({
    mutationFn: () =>
      apiJson<{ job_id: string }>(`/jobs/${encodeURIComponent(jobId ?? '')}/ocr`, {
        method: 'POST',
      }),
    onSuccess: (started) => {
      if (started?.job_id) setOcrJobId(started.job_id)
    },
  })
  useEffect(() => {
    if (ocrJob.data?.status === 'done' || ocrJob.data?.status === 'error') {
      void queryClient.invalidateQueries({ queryKey: ['admin', 'jobs', jobId] })
    }
  }, [jobId, ocrJob.data?.status, queryClient])
  const missing = query.error instanceof ApiError && query.error.status === 404
  const job = query.data
  const tool = job && hasArguments(job.pending_tool) ? job.pending_tool : null

  return (
    <div className="flex flex-col">
      <Link to="/admin/jobs" className="back-link w-fit">
        Back to jobs
      </Link>
      {query.isPending ? <TableSkeleton columns={2} /> : null}
      {query.isError ? (
        <ErrorState
          message={
            missing ? 'This job is not available.' : humanizeError(query.error)
          }
        />
      ) : null}
      {job ? (
        <>
          <div className="page-head">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <PageTitle>Job</PageTitle>
              {job.kind === 'ingest' && job.status === 'done' ? (
                <Button
                  type="button"
                  disabled={retry.isPending}
                  onClick={() => retry.mutate()}
                >
                  Retry
                </Button>
              ) : null}
            </div>
            {job.kind === 'ingest' && job.status === 'done' ? (
              <p className="page-lede">Run ingest again for the same source.</p>
            ) : null}
          </div>
          <section className="panel">
            <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
              <div>
                <dt className="metric-label">ID</dt>
                <dd className="mt-1 break-all font-mono text-xs">{job.id}</dd>
              </div>
              <div>
                <dt className="metric-label">Kind</dt>
                <dd className="mt-1 text-sm">{job.kind}</dd>
              </div>
              <div>
                <dt className="metric-label">Status</dt>
                <dd className="mt-1 text-sm">
                  {job.status ? (
                    <StatusChip tone={outcomeTone(job.status)}>{job.status}</StatusChip>
                  ) : null}
                </dd>
              </div>
              <div>
                <dt className="metric-label">Created</dt>
                <dd className="mt-1 text-sm">{formatJobTime(job.created)}</dd>
              </div>
              <div>
                <dt className="metric-label">Finished</dt>
                <dd className="mt-1 text-sm">{formatJobTime(job.finished)}</dd>
              </div>
              {job.source ? (
                <div className="sm:col-span-2">
                  <dt className="metric-label">Source</dt>
                  <dd className="mt-1 text-sm">
                    <SourceLink jobId={job.id} source={job.source} />
                  </dd>
                </div>
              ) : null}
              {job.status === 'needs_ocr' ? (
                <div className="sm:col-span-2">
                  <dt className="metric-label">OCR</dt>
                  <dd className="mt-1 text-sm">
                    <p>Ingestion is incomplete. This document needs OCR.</p>
                    <Button
                      type="button"
                      className="mt-3"
                      disabled={
                        runOcr.isPending ||
                        ocrJob.data?.status === 'pending' ||
                        ocrJob.data?.status === 'running'
                      }
                      onClick={() => runOcr.mutate()}
                    >
                      Run OCR
                    </Button>
                    {runOcr.isError ? (
                      <p className="mt-2" role="alert">
                        {humanizeError(runOcr.error)}
                      </p>
                    ) : null}
                    {ocrJob.data?.status === 'error' && ocrJob.data.error ? (
                      <p className="mt-2" role="alert">
                        {ocrJob.data.error}
                      </p>
                    ) : null}
                  </dd>
                </div>
              ) : null}
              {job.trace_id ? (
                <div className="sm:col-span-2">
                  <dt className="metric-label">Trace ID</dt>
                  <dd className="mt-1 break-all font-mono text-xs select-all">
                    {job.trace_id}
                  </dd>
                </div>
              ) : null}
              {job.events && job.events.length > 0 ? (
                <div className="sm:col-span-2">
                  <dt className="metric-label">Trace</dt>
                  <dd className="mt-1 text-sm">
                    <ol className="m-0 grid list-none gap-1 p-0">
                      {job.events.map((event: AdminJobEvent, index) => (
                        <li key={`${event.at ?? 'event'}-${index}`}>
                          <span className="text-muted-foreground">
                            {formatJobTime(event.at)}
                          </span>{' '}
                          {event.status}
                          {event.trace_id ? (
                            <span className="ml-2 break-all font-mono text-xs select-all text-foreground">
                              {event.trace_id}
                            </span>
                          ) : null}
                        </li>
                      ))}
                    </ol>
                  </dd>
                </div>
              ) : null}
              {job.kind === 'ingest' && job.status === 'done' && retry.isError ? (
                <div className="sm:col-span-2">
                  <p className="text-sm" role="alert">
                    {humanizeError(retry.error)}
                  </p>
                </div>
              ) : null}
              {job.status === 'error' || job.error ? (
                <div className="sm:col-span-2">
                  <dt className="metric-label">Error</dt>
                  <dd className="mt-1 text-sm">
                    {job.error ? (
                      <p className="whitespace-pre-wrap break-words">{job.error}</p>
                    ) : null}
                    {job.status === 'error' ? (
                      <Button
                        type="button"
                        className={job.error ? 'mt-3' : undefined}
                        disabled={retry.isPending}
                        onClick={() => retry.mutate()}
                      >
                        Retry
                      </Button>
                    ) : null}
                    {retry.isError ? (
                      <p className="mt-2" role="alert">
                        {humanizeError(retry.error)}
                      </p>
                    ) : null}
                  </dd>
                </div>
              ) : null}
              {alreadyStored(job.result) ? (
                <div className="sm:col-span-2">
                  <dt className="metric-label">Result</dt>
                  <dd className="mt-1 text-sm">
                    <AlreadyStored result={job.result} />
                  </dd>
                </div>
              ) : job.result != null ? (
                <div className="sm:col-span-2">
                  <dt className="metric-label">Result</dt>
                  <dd className="mt-1 whitespace-pre-wrap break-words text-sm">
                    {resultText(job.result)}
                  </dd>
                </div>
              ) : null}
              {tool ? (
                <div className="sm:col-span-2">
                  <dt className="metric-label">Arguments</dt>
                  <dd className="mt-1 text-sm">
                    {tool.name ? <p>{tool.name}</p> : null}
                    {tool.args && Object.keys(tool.args).length > 0 ? (
                      <dl className="mt-2 grid gap-1">
                        {Object.entries(tool.args).map(([key, value]) => (
                          <div key={key} className="flex gap-2">
                            <dt className="text-muted-foreground">{key}</dt>
                            <dd>
                              {typeof value === 'string'
                                ? value
                                : JSON.stringify(value)}
                            </dd>
                          </div>
                        ))}
                      </dl>
                    ) : null}
                  </dd>
                </div>
              ) : null}
            </dl>
          </section>
        </>
      ) : null}
    </div>
  )
}
