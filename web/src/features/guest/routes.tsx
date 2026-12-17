import type { RouteObject } from 'react-router-dom'

import { ListingCardPage } from '@/features/guest/ListingCardPage'
import { SearchPage } from '@/features/guest/SearchPage'

export const routes: RouteObject[] = [
  { path: '/search', element: <SearchPage /> },
  { path: '/listings/:listingId', element: <ListingCardPage /> },
]