import type { RouteObject } from 'react-router-dom'
import { Navigate } from 'react-router-dom'

import { DeskLayout } from '@/features/broker/DeskLayout'
import { EngagementPage } from '@/features/broker/EngagementPage'
import { GuardrailsPage } from '@/features/broker/GuardrailsPage'
import { JobDetailPage } from '@/features/broker/JobDetailPage'
import { JobsPage } from '@/features/broker/JobsPage'
import { ListingDetailPage } from '@/features/broker/ListingDetailPage'
import { ListingsPage } from '@/features/broker/ListingsPage'
import { SourcesPage } from '@/features/broker/SourcesPage'

export const routes: RouteObject[] = [
  {
    path: 'desk',
    element: <DeskLayout />,
    children: [
      { index: true, element: <Navigate to="listings" replace /> },
      { path: 'listings', element: <ListingsPage /> },
      { path: 'listings/:listingId', element: <ListingDetailPage /> },
      { path: 'sources', element: <SourcesPage /> },
      { path: 'jobs', element: <JobsPage /> },
      { path: 'jobs/:jobId', element: <JobDetailPage /> },
      { path: 'engagement', element: <EngagementPage /> },
      { path: 'guardrails', element: <GuardrailsPage /> },
    ],
  },
]