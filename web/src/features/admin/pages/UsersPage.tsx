import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { apiJson } from '@/api/client'
import { EmptyState } from '@/components/desk/EmptyState'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { StatusChip } from '@/components/desk/StatusChip'
import { Button } from '@/components/ui/button'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { CreateUserPage } from '@/features/admin/pages/CreateUserPage'
import type { AdminUsersResponse } from '@/features/admin/types'
import { humanizeError } from '@/features/auth/access'

export function UsersPage() {
  const [creating, setCreating] = useState(false)
  const query = useQuery({
    queryKey: ['admin', 'users'],
    queryFn: () => apiJson<AdminUsersResponse>('/admin/users'),
  })
  const users = query.data?.users ?? []

  return (
    <div className="flex flex-col">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="page-head">
          <PageTitle>Users</PageTitle>
          <p className="page-lede">Investor, broker, and admin accounts.</p>
        </div>
        <Button type="button" onClick={() => setCreating((open) => !open)}>
          {creating ? 'Close' : 'New user'}
        </Button>
      </div>
      {creating ? (
        <div className="mb-6">
          <CreateUserPage
            embedded
            onCreated={() => {
              setCreating(false)
              void query.refetch()
            }}
          />
        </div>
      ) : null}
      {query.isPending ? <TableSkeleton columns={2} /> : null}
      {query.isError ? <ErrorState message={humanizeError(query.error)} /> : null}
      {query.data && users.length === 0 ? (
        <EmptyState message="No users yet." />
      ) : null}
      {users.length > 0 ? (
        <div className="users-table-scroll">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Username</TableHead>
                <TableHead>Role</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {users.map((user) => (
                <TableRow key={user.id}>
                  <TableCell className="font-semibold">
                    <Link
                      className="font-semibold text-foreground no-underline hover:text-foreground"
                      to={`/admin/users/${user.id}`}
                    >
                      {user.username}
                    </Link>
                  </TableCell>
                  <TableCell>
                    <StatusChip tone="slate">{user.role}</StatusChip>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      ) : null}
    </div>
  )
}
