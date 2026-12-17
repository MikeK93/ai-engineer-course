import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'

import { useAppSelector } from '@/app/hooks'
import { PageSkeleton } from '@/components/desk/pageSkeletons'
import { redirectFor } from '@/features/auth/access'
import { useSessionReady } from '@/features/auth/session'

export function RouteGuard({ children }: { children: ReactNode }) {
  const ready = useSessionReady()
  const role = useAppSelector((state) => state.auth.role)
  const { pathname, search } = useLocation()

  if (!ready) {
    return <PageSkeleton />
  }

  const next = redirectFor(role, pathname, search)
  if (next) return <Navigate to={next} replace />
  return children
}
