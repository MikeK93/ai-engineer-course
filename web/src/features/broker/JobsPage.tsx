import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

import { apiJson } from '@/api/client'
import { EmptyState } from '@/components/desk/EmptyState'
import { JobBuckets } from '@/components/desk/JobBuckets'
import { JobsTableFrame, useJobsTablePage } from '@/components/desk/JobsTableWindow'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { StatusChip, outcomeTone } from '@/components/desk/StatusChip'
import type { JobView } from '@/components/desk/jobTypes'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatJobTime } from '@/features/admin/jobTime'
import { humanizeError } from '@/features/auth/access'
import { fetchJobs } from '@/features/broker/api'
import { brokerKeys } from '@/features/broker/queryKeys'

export function JobsPage() {
  const query = useQuery({
    queryKey: brokerKeys.jobs(),
    queryFn: async () => {
      const list = await fetchJobs()
      const statusById: Record<string, string> = {}
      await Promise.all(
        list.jobs.map(async (job) => {
          try {
            const detail = await apiJson<JobView>(`/jobs/${job.id}`)
            if (detail?.status) statusById[job.id] = detail.status
          } catch {
            // The row still shows when a status read fails.
          }
        }),
      )
      return { jobs: list.jobs, statusById }
    },
    refetchInterval: (current) => {
      const values = Object.values(current.state.data?.statusById ?? {})
      if (values.length === 0) return false
      return values.some((status) => status !== 'done' && status !== 'error')
        ? 4000
        : false
    },
  })
  const jobs = query.data?.jobs ?? []
  const tablePage = useJobsTablePage(jobs.length)

  return (
    <div className="flex flex-col">
      <div className="page-head">
        <PageTitle>Ingest jobs</PageTitle>
        <p className="page-lede">
          Extraction jobs from the sources you submitted.
        </p>
      </div>
      {query.isLoading ? <TableSkeleton columns={5} /> : null}
      {query.isError ? <ErrorState message={humanizeError(query.error)} /> : null}
      {!query.isLoading && jobs.length === 0 ? (
        <EmptyState message="No ingest jobs yet." />
      ) : null}
      {jobs.length > 0 ? (
        <>
          <JobBuckets
            jobs={jobs.map((row) => ({
              ...row,
              status: query.data?.statusById[row.id],
            }))}
            hrefFor={(id) => `/desk/jobs/${id}`}
          />
          <JobsTableFrame page={tablePage}>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Job</TableHead>
                  <TableHead>Kind</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Created at</TableHead>
                  <TableHead>Finished at</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {tablePage.rows(jobs).map((row) => {
                  const status = query.data?.statusById[row.id]
                  return (
                    <TableRow key={row.id}>
                      <TableCell className="font-mono text-xs">
                        <Link
                          className="text-foreground no-underline hover:underline"
                          to={`/desk/jobs/${row.id}`}
                        >
                          {row.id}
                        </Link>
                      </TableCell>
                      <TableCell>{row.kind}</TableCell>
                      <TableCell>
                        {status ? (
                          <StatusChip tone={outcomeTone(status)}>{status}</StatusChip>
                        ) : (
                          '—'
                        )}
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        {formatJobTime(row.created)}
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        {formatJobTime(row.finished)}
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </JobsTableFrame>
        </>
      ) : null}
    </div>
  )
}
