import { Link, useParams } from 'react-router-dom'

import { JobStatus } from '@/components/desk/JobStatus'
import { PageTitle } from '@/components/desk/PageTitle'
import { buttonVariants } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export function JobDetailPage() {
  const { jobId = '' } = useParams<{ jobId: string }>()

  return (
    <div className="flex max-w-2xl flex-col gap-5">
      <Link
        to="/jobs"
        className={cn(buttonVariants({ variant: 'ghost', size: 'sm' }), 'w-fit px-0')}
      >
        Jobs
      </Link>
      <PageTitle>Job</PageTitle>
      {jobId ? <JobStatus jobId={jobId} /> : null}
    </div>
  )
}
