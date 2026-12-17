import { useQuery } from '@tanstack/react-query'

import { EmptyState } from '@/components/desk/EmptyState'
import { ErrorState } from '@/components/desk/ErrorState'
import { EventTable } from '@/components/desk/EventTable'
import { PageTitle } from '@/components/desk/PageTitle'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { humanizeError } from '@/features/auth/access'
import { fetchGuardrails } from '@/features/broker/api'
import { brokerKeys } from '@/features/broker/queryKeys'

export function GuardrailsPage() {
  const query = useQuery({
    queryKey: brokerKeys.guardrails(),
    queryFn: fetchGuardrails,
  })
  const events = query.data?.events ?? []

  return (
    <div className="flex flex-col">
      <div className="page-head">
        <PageTitle>Guardrails</PageTitle>
        <p className="page-lede">
          Safety events on your listings. The triggering question stays off this
          desk.
        </p>
      </div>
      {query.isLoading ? <TableSkeleton columns={4} /> : null}
      {query.isError ? <ErrorState message={humanizeError(query.error)} /> : null}
      {!query.isLoading && events.length === 0 ? (
        <EmptyState message="No guardrail events yet." />
      ) : null}
      {events.length > 0 ? (
        <EventTable events={events} />
      ) : null}
    </div>
  )
}
