import type { RouteObject } from 'react-router-dom'

import { AdminLayout } from '@/features/admin/AdminLayout'
import { AdminGuardrailsPage } from '@/features/admin/pages/AdminGuardrailsPage'
import { DashboardPage } from '@/features/admin/pages/DashboardPage'
import { AdminJobDetailPage } from '@/features/admin/pages/AdminJobDetailPage'
import { AdminJobsPage } from '@/features/admin/pages/AdminJobsPage'
import { AdminSessionPage } from '@/features/admin/pages/AdminSessionPage'
import { UserDetailPage } from '@/features/admin/pages/UserDetailPage'
import { UserSessionPage } from '@/features/admin/pages/UserSessionPage'
import { UsersPage } from '@/features/admin/pages/UsersPage'

export const routes: RouteObject[] = [
  {
    path: 'admin',
    element: <AdminLayout />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: 'users', element: <UsersPage /> },
      { path: 'users/:userId', element: <UserDetailPage /> },
      { path: 'users/:userId/sessions/:sessionId', element: <UserSessionPage /> },
      { path: 'jobs', element: <AdminJobsPage /> },
      { path: 'jobs/:jobId', element: <AdminJobDetailPage /> },
      { path: 'guardrails', element: <AdminGuardrailsPage /> },
      { path: 'sessions/:sessionId', element: <AdminSessionPage /> },
    ],
  },
]
