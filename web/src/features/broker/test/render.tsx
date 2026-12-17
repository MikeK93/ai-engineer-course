/// <reference types="vitest" />

import { configureStore } from '@reduxjs/toolkit'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, type RenderOptions } from '@testing-library/react'
import type { ReactElement, ReactNode } from 'react'
import { Provider } from 'react-redux'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { expect } from 'vitest'

import { authSlice } from '@/app/authSlice'

type Options = Omit<RenderOptions, 'wrapper'> & {
  route?: string
  /** When set, wraps the tree in a matching `Route` so `useParams` resolves. */
  routePath?: string
  role?: string | null
  username?: string | null
}

export function expectNoUiApiCalls(
  apiMock: { mock: { calls: unknown[][] } },
): void {
  expect(
    apiMock.mock.calls.every(([path]) => !String(path).includes('/ui')),
  ).toBe(true)
}

export function renderBroker(ui: ReactElement, options: Options = {}) {
  const {
    route = '/desk/listings',
    routePath,
    role = 'Broker',
    username = 'broker-test',
    ...renderOptions
  } = options

  const store = configureStore({
    reducer: { auth: authSlice.reducer },
    preloadedState: {
      auth: { username, role },
    },
  })

  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })

  function Wrapper({ children }: { children: ReactNode }) {
    const routed = routePath ? (
      <Routes>
        <Route path={routePath} element={children} />
      </Routes>
    ) : (
      children
    )

    return (
      <Provider store={store}>
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={[route]}>{routed}</MemoryRouter>
        </QueryClientProvider>
      </Provider>
    )
  }

  return {
    store,
    queryClient,
    ...render(ui, { wrapper: Wrapper, ...renderOptions }),
  }
}