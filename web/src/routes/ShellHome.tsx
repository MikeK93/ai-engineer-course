import { Navigate } from 'react-router-dom'

import { useAppSelector } from '@/app/hooks'
import { PageSkeleton } from '@/components/desk/pageSkeletons'
import { homeForRole } from '@/features/auth/access'
import { useSessionReady } from '@/features/auth/session'

export function ShellHome() {
  const ready = useSessionReady()
  const role = useAppSelector((state) => state.auth.role)
  if (!ready) {
    return <PageSkeleton />
  }
  return <Navigate to={homeForRole(role)} replace />
}
