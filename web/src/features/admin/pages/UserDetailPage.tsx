import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { ApiError, apiJson } from '@/api/client'
import { BrokerListingsTable } from '@/components/desk/BrokerListingsTable'
import { EmptyState } from '@/components/desk/EmptyState'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { StatusChip } from '@/components/desk/StatusChip'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import type { AdminUserDetail, UserLimits } from '@/features/admin/types'
import { humanizeError } from '@/features/auth/access'

type LimitKind = 'rate' | 'budget' | 'submissions'

function usd(value: number): string {
  return `$${value.toFixed(2)}`
}

function budgetDetail(budget: UserLimits['budget']): string {
  const total = `${usd(budget.spent_usd)} of ${usd(budget.cap_usd)} used today`
  if (budget.key_usd == null || budget.browser_usd == null) return total
  return `${total} (${usd(budget.key_usd)} key, ${usd(budget.browser_usd)} browser)`
}

function limitRows(limits: UserLimits): { kind: LimitKind; title: string; detail: string }[] {
  const rows: { kind: LimitKind; title: string; detail: string }[] = [
    {
      kind: 'rate',
      title: 'Rate limit',
      detail: `${limits.rate.remaining} of ${limits.rate.limit} requests left`,
    },
    {
      kind: 'budget',
      title: 'Key budget',
      detail: budgetDetail(limits.budget),
    },
  ]
  if (limits.submissions) {
    const sub = limits.submissions
    rows.push({
      kind: 'submissions',
      title: 'Submissions',
      detail: `${sub.used} of ${sub.cap} used today. ${
        sub.revoked ? 'Revoked until 00:00 UTC.' : 'Resets at 00:00 UTC.'
      }`,
    })
  }
  return rows
}

export function UserDetailPage() {
  const { userId } = useParams<{ userId: string }>()
  const queryClient = useQueryClient()
  const [password, setPassword] = useState('')
  const [resetDone, setResetDone] = useState(false)
  const [acting, setActing] = useState<string | null>(null)
  const query = useQuery({
    queryKey: ['admin', 'users', userId],
    enabled: Boolean(userId),
    queryFn: () => apiJson<AdminUserDetail>(`/admin/users/${userId}`),
  })
  const reset = useMutation({
    mutationFn: (next: string) =>
      apiJson<void>(`/admin/users/${userId}/password`, {
        method: 'POST',
        body: JSON.stringify({ password: next }),
      }),
    onSuccess: () => {
      setPassword('')
      setResetDone(true)
    },
    onError: () => {
      setResetDone(false)
    },
  })
  const limits = useMutation({
    mutationFn: ({ kind, action }: { kind: LimitKind; action: 'refresh' | 'revoke' }) =>
      apiJson<void>(`/admin/users/${userId}/limits/${kind}/${action}`, { method: 'POST' }),
    onMutate: ({ kind, action }) => {
      setActing(`${kind}:${action}`)
    },
    onSettled: async () => {
      setActing(null)
      await queryClient.invalidateQueries({ queryKey: ['admin', 'users', userId] })
    },
  })
  const missing = query.error instanceof ApiError && query.error.status === 404
  const user = query.data

  return (
    <div className="flex flex-col">
      <Link to="/admin/users" className="back-link w-fit">
        Back to users
      </Link>
      {query.isPending ? <TableSkeleton columns={3} /> : null}
      {query.isError ? (
        <ErrorState
          message={missing ? 'This user is not available.' : humanizeError(query.error)}
        />
      ) : null}
      {user ? (
        <>
          <div className="page-head">
            <PageTitle>{user.username}</PageTitle>
            <p className="page-lede">
              <StatusChip tone="slate">{user.role}</StatusChip>
            </p>
          </div>
          <section className="panel mb-8">
            <h2 className="mb-3 text-[18px] font-semibold">Reset password</h2>
            <form
              className="flex flex-col gap-[18px]"
              onSubmit={(event) => {
                event.preventDefault()
                setResetDone(false)
                reset.mutate(password)
              }}
            >
              <div className="grid gap-2">
                <Label htmlFor="new-password">New password</Label>
                <Input
                  id="new-password"
                  type="password"
                  autoComplete="new-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                />
              </div>
              <div className="flex flex-wrap gap-2.5 pt-1">
                <Button type="submit" disabled={reset.isPending}>
                  {reset.isPending ? 'Resetting…' : 'Reset password'}
                </Button>
              </div>
            </form>
            {reset.isError ? (
              <div className="mt-4">
                <ErrorState message={humanizeError(reset.error)} />
              </div>
            ) : null}
            {resetDone ? <p className="mt-4 text-sm">Password updated.</p> : null}
          </section>
          {user.limits ? (
            <section className="panel mb-8">
              <h2 className="mb-3 text-[18px] font-semibold">Limits</h2>
              <div className="flex flex-col gap-4">
                {limitRows(user.limits).map((row) => (
                  <div
                    key={row.kind}
                    className="flex flex-wrap items-center justify-between gap-3"
                  >
                    <div>
                      <p className="font-semibold">{row.title}</p>
                      <p className="text-sm text-muted-foreground">{row.detail}</p>
                    </div>
                    <div className="flex flex-wrap gap-2.5">
                      <Button
                        type="button"
                        aria-label={`Refresh ${row.title.toLowerCase()}`}
                        disabled={limits.isPending}
                        onClick={() => limits.mutate({ kind: row.kind, action: 'refresh' })}
                      >
                        {acting === `${row.kind}:refresh` ? 'Refreshing…' : 'Refresh'}
                      </Button>
                      <Button
                        type="button"
                        variant="destructive"
                        aria-label={`Revoke ${row.title.toLowerCase()}`}
                        disabled={limits.isPending}
                        onClick={() => limits.mutate({ kind: row.kind, action: 'revoke' })}
                      >
                        {acting === `${row.kind}:revoke` ? 'Revoking…' : 'Revoke'}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
              {limits.isError ? (
                <div className="mt-4">
                  <ErrorState message={humanizeError(limits.error)} />
                </div>
              ) : null}
            </section>
          ) : null}
          <h2 className="mb-3 text-[18px] font-semibold">Sessions</h2>
          {user.sessions.length === 0 ? (
            <EmptyState message="No sessions." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Listing</TableHead>
                  <TableHead>Waiting</TableHead>
                  <TableHead>Transcript</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {user.sessions.map((session) => (
                  <TableRow key={session.session_id}>
                    <TableCell>{session.name || 'General'}</TableCell>
                    <TableCell>
                      {session.waiting ? (
                        <StatusChip tone="waiting">Waiting</StatusChip>
                      ) : (
                        '—'
                      )}
                    </TableCell>
                    <TableCell>
                      <Link
                        to={`/admin/users/${user.id}/sessions/${session.session_id}`}
                      >
                        Open
                      </Link>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          {user.role === 'Investor' ? (
            <section className="mt-8">
              <h2 className="mb-3 text-[18px] font-semibold">Watchlist</h2>
              {(user.saved ?? []).length === 0 ? (
                <EmptyState message="Nothing saved." />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Address</TableHead>
                      <TableHead>City</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {user.saved?.map((row) => (
                      <TableRow key={row.listing_id}>
                        <TableCell>{row.address || row.listing_id}</TableCell>
                        <TableCell>{row.city || '—'}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </section>
          ) : null}
          {user.role === 'Broker' ? (
            <section className="mt-8">
              <h2 className="mb-3 text-[18px] font-semibold">Listings</h2>
              {(user.listings ?? []).length === 0 ? (
                <EmptyState message="No listings." />
              ) : (
                <BrokerListingsTable
                  listings={user.listings ?? []}
                  onRemoved={async () => {
                    await queryClient.invalidateQueries({
                      queryKey: ['admin', 'users', userId],
                    })
                  }}
                />
              )}
            </section>
          ) : null}
        </>
      ) : null}
    </div>
  )
}
