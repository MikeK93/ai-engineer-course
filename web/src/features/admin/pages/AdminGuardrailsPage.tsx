import { useQuery } from '@tanstack/react-query'

import { apiJson } from '@/api/client'
import { EmptyState } from '@/components/desk/EmptyState'
import { ErrorState } from '@/components/desk/ErrorState'
import { EventTable } from '@/components/desk/EventTable'
import { PageTitle } from '@/components/desk/PageTitle'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { humanizeError } from '@/features/auth/access'
import type { AdminGuardrailsResponse } from '@/features/admin/types'

export function AdminGuardrailsPage() {
  const { data, isPending, isError, error } = useQuery({
    queryKey: ['admin', 'guardrails'],
    queryFn: () => apiJson<AdminGuardrailsResponse>('/admin/guardrails'),
  })

  return (
    <div className="flex flex-col">
      <div className="page-head">
        <PageTitle>Guardrails</PageTitle>
        <p className="page-lede">
          Every safety event in the system, including the question that triggered
          it.
        </p>
      </div>
      {isPending ? <TableSkeleton columns={6} /> : null}
      {isError ? <ErrorState message={humanizeError(error)} /> : null}
      {data && data.events.length === 0 ? (
        <EmptyState message="No guardrail events yet." />
      ) : null}
      {data && data.events.length > 0 ? (
        <EventTable events={data.events} showQuestion />
      ) : null}
    </div>
  )
}
