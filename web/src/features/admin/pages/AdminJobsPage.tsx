import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

import { apiJson } from '@/api/client'
import { EmptyState } from '@/components/desk/EmptyState'
import { JobBuckets } from '@/components/desk/JobBuckets'
import { JobsTableFrame, useJobsTablePage } from '@/components/desk/JobsTableWindow'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import type { JobView } from '@/components/desk/jobTypes'
import { StatusChip, outcomeTone } from '@/components/desk/StatusChip'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatJobTime } from '@/features/admin/jobTime'
import type { AdminJobsResponse } from '@/features/admin/types'
import { humanizeError } from '@/features/auth/access'

export function AdminJobsPage() {
  const query = useQuery({
    queryKey: ['admin', 'jobs'],
    queryFn: async () => {
      const data = await apiJson<AdminJobsResponse>('/admin/jobs')
      if (data.jobs.every((job) => job.status)) return data
      const jobs = await Promise.all(
        data.jobs.map(async (job) => {
          if (job.status) return job
          try {
            const detail = await apiJson<JobView>(`/jobs/${job.id}`)
            return detail?.status ? { ...job, status: detail.status } : job
          } catch {
            return job
          }
        }),
      )
      return { jobs }
    },
    refetchInterval: (current) => {
      const jobs = current.state.data?.jobs ?? []
      if (jobs.length === 0) return false
      return jobs.some((job) => job.status !== 'done' && job.status !== 'error')
        ? 4000
        : false
    },
  })
  const jobs = query.data?.jobs ?? []
  const tablePage = useJobsTablePage(jobs.length)

  return (
    <div className="flex flex-col">
      <div className="page-head">
        <PageTitle>Jobs</PageTitle>
        <p className="page-lede">Ingest and investor jobs across the desk.</p>
      </div>
      {query.isPending ? <TableSkeleton columns={5} /> : null}
      {query.isError ? <ErrorState message={humanizeError(query.error)} /> : null}
      {query.data && jobs.length === 0 ? (
        <EmptyState message="No jobs yet." />
      ) : null}
      {jobs.length > 0 ? (
        <>
          <JobBuckets jobs={jobs} hrefFor={(id) => `/admin/jobs/${id}`} />
          <JobsTableFrame page={tablePage}>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>ID</TableHead>
                  <TableHead>Kind</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Created on</TableHead>
                  <TableHead>Finished on</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {tablePage.rows(jobs).map((job) => (
                  <TableRow key={job.id}>
                    <TableCell className="font-mono text-xs">
                      <Link
                        className="text-foreground no-underline hover:underline"
                        to={`/admin/jobs/${job.id}`}
                      >
                        {job.id}
                      </Link>
                    </TableCell>
                    <TableCell>{job.kind}</TableCell>
                    <TableCell>
                      {job.status ? (
                        <StatusChip tone={outcomeTone(job.status)}>{job.status}</StatusChip>
                      ) : (
                        '—'
                      )}
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      {formatJobTime(job.created)}
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      {formatJobTime(job.finished)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </JobsTableFrame>
        </>
      ) : null}
    </div>
  )
}
