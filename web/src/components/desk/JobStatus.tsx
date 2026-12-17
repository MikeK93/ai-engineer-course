import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { apiJson, apiUrl } from '@/api/client'
import { ErrorState } from '@/components/desk/ErrorState'
import { JobStatusSkeleton } from '@/components/desk/pageSkeletons'
import {
  alreadyStored,
  jobAnswers,
  storedListingIds,
  terminalStatus,
  type JobSource,
  type JobView,
} from '@/components/desk/jobTypes'
import { StatusChip, outcomeTone } from '@/components/desk/StatusChip'
import { toolLabel } from '@/components/desk/toolLabel'
import { humanizeError } from '@/features/auth/access'
import { formatJobTime } from '@/features/admin/jobTime'
import { Button } from '@/components/ui/button'

function statusWord(status: string): string {
  if (status === 'needs_confirm') return 'waiting'
  if (status === 'needs_ocr') return 'needs OCR'
  if (status === 'pending' || status === 'running') return status
  if (status === 'done') return 'done'
  if (status === 'error') return 'error'
  return status
}

function waitingOnUser(status: string | undefined): boolean {
  return terminalStatus(status) || status === 'needs_ocr'
}

function heldByOther(result: unknown): boolean {
  if (!result || typeof result !== 'object' || Array.isArray(result)) return false
  return (result as { held_by_other?: unknown }).held_by_other === true
}

function missingPlace(result: unknown): string[] {
  if (!result || typeof result !== 'object' || Array.isArray(result)) return []
  const missing = (result as { missing?: unknown }).missing
  if (!Array.isArray(missing)) return []
  return missing.filter((item): item is string => typeof item === 'string' && item !== '')
}

function missingSentence(fields: string[]): string {
  const label = fields.join(' and ')
  return `${label} ${fields.length === 1 ? 'is' : 'are'} not in this document.`
}

export function AlreadyStored({ result }: { result: unknown }) {
  const ids = storedListingIds(result)
  const missing = missingPlace(result)
  if (ids.length === 0) {
    return (
      <p className="text-sm">
        {heldByOther(result)
          ? 'This document is already in the corpus. A listing for it belongs to another account.'
          : 'This document is already in the corpus. No listing was extracted from it.'}
      </p>
    )
  }
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm">
        This document is already in the corpus. A listing for it is on your desk.
      </p>
      {ids.map((id) => (
        <Link
          key={id}
          to={`/desk/listings/${encodeURIComponent(id)}`}
          className="text-sm font-medium text-foreground underline"
        >
          {ids.length === 1 ? 'Open listing' : `Open listing ${id.slice(0, 8)}`}
        </Link>
      ))}
      {heldByOther(result) ? (
        <p className="text-sm">
          Another account already has a listing for this document.
        </p>
      ) : null}
      {missing.length > 0 ? (
        <p className="text-sm">{missingSentence(missing)}</p>
      ) : null}
    </div>
  )
}

function SourceLink({ jobId, source }: { jobId: string; source: JobSource }) {
  const external = source.kind === 'link' && /^https?:\/\//i.test(source.locator)
  if (!source.viewable) {
    return <span className="break-all">{source.locator}</span>
  }
  const href = external
    ? source.locator
    : apiUrl(`/jobs/${encodeURIComponent(jobId)}/source`)
  return (
    <a href={href} target="_blank" rel="noreferrer" className="break-all">
      {source.locator}
    </a>
  )
}

export function JobStatus({
  jobId,
  onDone,
}: {
  jobId: string
  onDone?: (job: JobView) => void
}) {
  const queryClient = useQueryClient()
  const onDoneRef = useRef(onDone)
  onDoneRef.current = onDone
  const [ocrJobId, setOcrJobId] = useState<string | null>(null)
  const query = useQuery({
    queryKey: ['job-status', jobId],
    queryFn: () => apiJson<JobView>(`/jobs/${encodeURIComponent(jobId)}`),
    retry: false,
    refetchInterval: (current) => {
      const status = current.state.data?.status
      if (!status || waitingOnUser(status)) return false
      return 4000
    },
  })
  const ocrJob = useQuery({
    queryKey: ['job-status', ocrJobId],
    enabled: Boolean(ocrJobId),
    queryFn: () => apiJson<JobView>(`/jobs/${encodeURIComponent(ocrJobId ?? '')}`),
    retry: false,
    refetchInterval: (current) => {
      const status = current.state.data?.status
      if (!status || terminalStatus(status)) return false
      return 2000
    },
  })

  useEffect(() => {
    setOcrJobId(null)
  }, [jobId])

  useEffect(() => {
    if (query.data && terminalStatus(query.data.status)) {
      onDoneRef.current?.(query.data)
    }
  }, [query.data])

  useEffect(() => {
    const status = ocrJob.data?.status
    if (status === 'done' || status === 'error') {
      void queryClient.invalidateQueries({ queryKey: ['job-status', jobId] })
    }
  }, [jobId, ocrJob.data?.status, queryClient])

  const runOcr = useMutation({
    mutationFn: () =>
      apiJson<{ job_id: string }>(`/jobs/${encodeURIComponent(jobId)}/ocr`, {
        method: 'POST',
      }),
    onSuccess: (started) => {
      if (started?.job_id) setOcrJobId(started.job_id)
    },
  })

  const retry = useMutation({
    mutationFn: () =>
      apiJson<JobView>(`/jobs/${encodeURIComponent(jobId)}/retry`, {
        method: 'POST',
      }),
    onSuccess: (updated) => {
      if (updated && typeof updated === 'object' && 'status' in updated) {
        queryClient.setQueryData(['job-status', jobId], updated)
      } else {
        void query.refetch()
      }
    },
  })

  const confirm = useMutation({
    mutationFn: (allow: boolean) =>
      apiJson<JobView>(`/jobs/${encodeURIComponent(jobId)}/confirm`, {
        method: 'POST',
        body: JSON.stringify({ allow }),
      }),
    onSuccess: (updated) => {
      if (updated && typeof updated === 'object' && 'status' in updated) {
        queryClient.setQueryData(['job-status', jobId], updated)
      } else {
        void query.refetch()
      }
    },
  })

  if (query.isPending) {
    return <JobStatusSkeleton />
  }
  if (query.isError) {
    return <ErrorState message={humanizeError(query.error)} />
  }
  const job = query.data
  if (!job?.status) return null

  const tone = outcomeTone(
    job.status === 'needs_confirm' ? 'waiting' : job.status,
  )
  const pending = job.status === 'needs_confirm' ? job.pending_tool : null
  const answers = jobAnswers(job.result)

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm font-medium">{job.kind}</p>
        <StatusChip tone={tone}>{statusWord(job.status)}</StatusChip>
        {typeof job.processed === 'number' && typeof job.total === 'number' ? (
          <p className="text-sm text-muted-foreground tabular-nums">
            {job.processed} of {job.total}
          </p>
        ) : null}
      </div>
      {job.kind === 'ingest' && job.status === 'done' ? (
        <div className="flex flex-col gap-2">
          <p className="text-sm">Run ingest again for the same source.</p>
          <div>
            <Button
              type="button"
              disabled={retry.isPending}
              onClick={() => retry.mutate()}
            >
              Retry
            </Button>
          </div>
          {retry.isError ? (
            <p className="text-sm" role="alert">
              {humanizeError(retry.error)}
            </p>
          ) : null}
        </div>
      ) : null}
      {job.kind === 'ingest' ? (
        <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
          <div>
            <dt className="metric-label">Created</dt>
            <dd className="mt-1 text-sm">{formatJobTime(job.created)}</dd>
          </div>
          <div>
            <dt className="metric-label">Finished</dt>
            <dd className="mt-1 text-sm">{formatJobTime(job.finished)}</dd>
          </div>
          {job.source?.locator ? (
            <div className="sm:col-span-2">
              <dt className="metric-label">Source</dt>
              <dd className="mt-1 text-sm">
                <SourceLink jobId={job.id} source={job.source} />
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}
      {alreadyStored(job.result) ? (
        <AlreadyStored result={job.result} />
      ) : null}
      {job.status === 'error' ? (
        <div className="flex flex-col gap-2">
          {job.error ? <p className="text-sm">{job.error}</p> : null}
          <div>
            <Button
              type="button"
              disabled={retry.isPending}
              onClick={() => retry.mutate()}
            >
              Retry
            </Button>
          </div>
          {retry.isError ? (
            <p className="text-sm" role="alert">
              {humanizeError(retry.error)}
            </p>
          ) : null}
        </div>
      ) : null}
      {job.status === 'needs_ocr' ? (
        <div className="flex flex-col gap-2">
          <p className="text-sm">
            Ingestion is incomplete. This document needs OCR.
          </p>
          <div>
            <Button
              type="button"
              disabled={
                runOcr.isPending ||
                ocrJob.data?.status === 'pending' ||
                ocrJob.data?.status === 'running'
              }
              onClick={() => runOcr.mutate()}
            >
              Run OCR
            </Button>
          </div>
          {job.error ? (
            <p className="text-sm" role="alert">
              {job.error}
            </p>
          ) : null}
          {runOcr.isError ? (
            <p className="mt-2 text-sm" role="alert">
              {humanizeError(runOcr.error)}
            </p>
          ) : null}
        </div>
      ) : null}
      {!job.error && ocrJob.data?.status === 'error' && ocrJob.data.error ? (
        <p className="text-sm" role="alert">
          {ocrJob.data.error}
        </p>
      ) : null}
      {pending ? (
        <div className="confirm-card rounded-lg border border-border bg-card p-4">
          <p className="text-sm font-medium">
            {pending.name ? toolLabel(pending.name) : 'Confirmation'}
          </p>
          {pending.args && Object.keys(pending.args).length > 0 ? (
            <dl className="mt-2 grid gap-1 text-sm">
              {Object.entries(pending.args).map(([key, value]) => (
                <div key={key} className="flex gap-2">
                  <dt className="text-muted-foreground">{key}</dt>
                  <dd>
                    {typeof value === 'string' ? value : JSON.stringify(value)}
                  </dd>
                </div>
              ))}
            </dl>
          ) : null}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={confirm.isPending}
              onClick={() => confirm.mutate(true)}
            >
              Allow
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={confirm.isPending}
              onClick={() => confirm.mutate(false)}
            >
              Deny
            </Button>
          </div>
          {confirm.isError ? (
            <p className="mt-2 text-sm" role="alert">
              {humanizeError(confirm.error)}
            </p>
          ) : null}
        </div>
      ) : null}
      {answers.map((answer) => (
        <p key={answer} className="whitespace-pre-wrap text-sm">
          {answer}
        </p>
      ))}
    </div>
  )
}
