import { Link, useParams } from 'react-router-dom'

import { JobStatus } from '@/components/desk/JobStatus'
import { PageTitle } from '@/components/desk/PageTitle'

export function JobDetailPage() {
  const { jobId = '' } = useParams<{ jobId: string }>()

  return (
    <div className="flex flex-col">
      <Link to="/desk/jobs" className="back-link w-fit">
        Back to ingest jobs
      </Link>
      <div className="page-head">
        <PageTitle>Job</PageTitle>
      </div>
      {jobId ? <JobStatus jobId={jobId} /> : null}
    </div>
  )
}
