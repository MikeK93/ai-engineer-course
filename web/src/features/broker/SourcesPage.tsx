import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'

import { useAppSelector } from '@/app/hooks'
import { EmptyState } from '@/components/desk/EmptyState'
import { ErrorState } from '@/components/desk/ErrorState'
import { JobStatus } from '@/components/desk/JobStatus'
import { alreadyStored, type JobView } from '@/components/desk/jobTypes'
import { PageTitle } from '@/components/desk/PageTitle'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { SourceDocumentLink } from '@/components/desk/SourceDocumentLink'
import { SourceForm } from '@/components/desk/SourceForm'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { humanizeError, normalizeRole } from '@/features/auth/access'
import { deleteSource, fetchSources, submitSource } from '@/features/broker/api'
import { brokerKeys } from '@/features/broker/queryKeys'
import type { SourceRow, SourceSubmitBody } from '@/features/broker/types'

function allowanceText(used: number, cap: number, revoked: boolean): string {
  const reset = revoked ? 'Revoked until 00:00 UTC.' : 'Resets at 00:00 UTC.'
  return `${used} of ${cap} submissions used today. ${reset}`
}

function addedOn(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toISOString().slice(0, 10)
}

function typeLabel(kind: string): string {
  if (kind === 'file') return 'File'
  if (kind === 'link') return 'Link'
  return kind
}

export function SourcesPage() {
  const queryClient = useQueryClient()
  const role = useAppSelector((state) => state.auth.role)
  const jobsTo = normalizeRole(role) === 'admin' ? '/admin/jobs' : '/desk/jobs'
  const sourcesQuery = useQuery({
    queryKey: brokerKeys.sources(),
    queryFn: fetchSources,
  })
  const [formError, setFormError] = useState<string | null>(null)
  const [addOpen, setAddOpen] = useState(false)
  const [jobId, setJobId] = useState<string | null>(null)
  const [pendingDelete, setPendingDelete] = useState<string | null>(null)
  const onIngestDone = useCallback(
    (job: JobView) => {
      if (!alreadyStored(job.result)) return
      void queryClient.invalidateQueries({ queryKey: brokerKeys.sources() })
      void queryClient.invalidateQueries({ queryKey: brokerKeys.listings() })
    },
    [queryClient],
  )

  const submitMutation = useMutation({
    mutationFn: (body: SourceSubmitBody) => submitSource(body),
    onSuccess: async (result) => {
      setFormError(null)
      setJobId(result.job_id)
      await queryClient.invalidateQueries({ queryKey: brokerKeys.sources() })
      await queryClient.invalidateQueries({ queryKey: brokerKeys.jobs() })
      toast.success('Source submitted')
    },
    onError: (error) => {
      const message = humanizeError(error)
      setFormError(message)
      toast.error(message)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (sourceId: string) => deleteSource(sourceId),
    onSuccess: async () => {
      setPendingDelete(null)
      await queryClient.invalidateQueries({ queryKey: brokerKeys.sources() })
      await queryClient.invalidateQueries({ queryKey: brokerKeys.listings() })
      toast.success('Source deleted')
    },
    onError: (error) => {
      toast.error(humanizeError(error))
    },
  })

  const sources = sourcesQuery.data?.sources ?? []

  return (
    <div className="flex flex-col">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="page-head">
          <PageTitle>Sources</PageTitle>
          <p className="page-lede">
            Add a source document by file or by one link. Extraction runs as an
            ingest job and adds listings to your private list.
          </p>
          {sourcesQuery.data ? (
            <p className="text-[13px] text-muted-foreground">
              {allowanceText(
                sourcesQuery.data.submissions_used ?? 0,
                sourcesQuery.data.submissions_cap ?? 10,
                sourcesQuery.data.submissions_revoked ?? false,
              )}
            </p>
          ) : null}
        </div>
        <Dialog
          open={addOpen}
          onOpenChange={(next) => {
            setAddOpen(next)
            if (next) setFormError(null)
          }}
        >
          <DialogTrigger render={<Button type="button" />}>Add a source</DialogTrigger>
          <DialogContent className="sm:max-w-lg">
            <DialogHeader>
              <DialogTitle>Add a source</DialogTitle>
            </DialogHeader>
            <SourceForm
              pending={submitMutation.isPending}
              error={formError}
              onSubmit={(body) => submitMutation.mutateAsync(body)}
              onDone={() => setAddOpen(false)}
            />
          </DialogContent>
        </Dialog>
      </div>
      {jobId ? (
        <div className="mb-4 flex flex-col gap-2">
          <p className="text-sm text-muted-foreground">
            Ingest job <span className="font-mono text-foreground">{jobId}</span>
          </p>
          <JobStatus jobId={jobId} onDone={onIngestDone} />
        </div>
      ) : null}
      <div className="flex min-w-0 flex-col gap-3">
          {sourcesQuery.isLoading ? <TableSkeleton columns={5} /> : null}
          {sourcesQuery.isError ? (
            <ErrorState message={humanizeError(sourcesQuery.error)} />
          ) : null}
          {!sourcesQuery.isLoading && !sourcesQuery.isError && sources.length === 0 ? (
            <EmptyState message="No sources submitted yet." />
          ) : null}
          {sources.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Source</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Added</TableHead>
                  <TableHead className="text-right">Listings</TableHead>
                  <TableHead className="text-right">
                    <span className="sr-only">Actions</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {sources.map((row) => (
                  <TableRow key={row.id}>
                    <TableCell className="max-w-md truncate font-semibold">
                      <SourceDocumentLink
                        sourceId={row.id}
                        locator={row.locator}
                        className="block truncate font-semibold text-foreground underline"
                      />
                    </TableCell>
                    <TableCell>{typeLabel(row.kind)}</TableCell>
                    <TableCell className="whitespace-nowrap">
                      {addedOn(row.submitted_at)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {row.listing_count ?? 0}
                    </TableCell>
                    <TableCell className="text-right">
                      {pendingDelete === row.id ? (
                        <span className="inline-flex flex-wrap items-center justify-end gap-2">
                          <span className="text-xs text-muted-foreground">
                            This deletes that source&apos;s listings.
                          </span>
                          <Button
                            type="button"
                            size="sm"
                            variant="destructive"
                            disabled={deleteMutation.isPending}
                            onClick={() => deleteMutation.mutate(row.id)}
                          >
                            Confirm delete
                          </Button>
                        </span>
                      ) : (
                        <Button
                          type="button"
                          size="sm"
                          variant="destructive"
                          disabled={deleteMutation.isPending}
                          onClick={() => setPendingDelete(row.id)}
                        >
                          Delete
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : null}
          <span className="text-[13px] text-muted-foreground">
            Follow extraction on <Link to={jobsTo}>Ingest jobs</Link>.
          </span>
        </div>
    </div>
  )
}
