import { configureStore } from '@reduxjs/toolkit'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { Provider } from 'react-redux'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

import { authSlice } from '@/app/authSlice'
import { ListingCardPage } from '@/features/guest/ListingCardPage'

export function renderGuestRoute(
  ui: ReactElement,
  initialPath: string,
  role: string | null = null,
): ReturnType<typeof render> {
  const store = configureStore({
    reducer: { auth: authSlice.reducer },
    preloadedState: {
      auth: { username: role ? 'ada' : null, role },
    },
  })
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })
  return render(
    <Provider store={store}>
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[initialPath]}>{ui}</MemoryRouter>
      </QueryClientProvider>
    </Provider>,
  )
}

export function renderListingCard(listingId: string, role: string | null = null) {
  return renderGuestRoute(
    <Routes>
      <Route path="/listings/:listingId" element={<ListingCardPage />} />
    </Routes>,
    `/listings/${listingId}`,
    role,
  )
}