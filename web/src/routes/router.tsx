import type { RouteObject } from 'react-router-dom'
import { createBrowserRouter } from 'react-router-dom'

import { AppShell } from '@/components/layout/AppShell'
import { ShellHome } from '@/routes/ShellHome'

async function loadFeatureRoutes(
  loader: () => Promise<{ routes?: RouteObject[] }>,
): Promise<RouteObject[]> {
  try {
    const mod = await loader()
    return mod.routes ?? []
  } catch {
    return []
  }
}

export async function createAppRouter() {
  const [guest, auth, investor, broker, admin] = await Promise.all([
    loadFeatureRoutes(() => import('@/features/guest/routes')),
    loadFeatureRoutes(() => import('@/features/auth/routes')),
    loadFeatureRoutes(() => import('@/features/investor/routes')),
    loadFeatureRoutes(() => import('@/features/broker/routes')),
    loadFeatureRoutes(() => import('@/features/admin/routes')),
  ])

  return createBrowserRouter([
    {
      path: '/',
      element: <AppShell />,
      children: [
        { index: true, element: <ShellHome /> },
        ...guest,
        ...auth,
        ...investor,
        ...broker,
        ...admin,
      ],
    },
  ])
}