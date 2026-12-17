import { configureStore } from '@reduxjs/toolkit'
import { render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { Provider } from 'react-redux'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { authSlice } from '@/app/authSlice'
import { RoleNav } from '@/components/desk/RoleNav'
import { SessionGateProvider } from '@/features/auth/session'

function renderNav(role: string, path: string) {
  const store = configureStore({
    reducer: { auth: authSlice.reducer },
    preloadedState: { auth: { username: 'ada', role } },
  })

  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <Provider store={store}>
        <SessionGateProvider ready>
          <MemoryRouter initialEntries={[path]}>{children}</MemoryRouter>
        </SessionGateProvider>
      </Provider>
    )
  }

  return render(<RoleNav />, { wrapper: Wrapper })
}

describe('RoleNav', () => {
  it('links an admin to the sources page', () => {
    renderNav('Admin', '/admin')
    const sources = screen.getByRole('link', { name: 'Sources' })
    expect(sources).toHaveAttribute('href', '/desk/sources')
    expect(screen.getByRole('link', { name: 'Listings' })).toHaveAttribute(
      'href',
      '/desk/listings',
    )
    expect(screen.getByRole('link', { name: 'Dashboard' })).toBeInTheDocument()
  })

  it('keeps Jobs current on a job detail route', () => {
    renderNav('Admin', '/admin/jobs/abc')
    expect(screen.getByRole('link', { name: 'Jobs' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    expect(screen.getByRole('link', { name: 'Dashboard' })).not.toHaveAttribute(
      'aria-current',
    )
  })

  it('shows an investor Sessions and no separate Ask tab', () => {
    renderNav('Investor', '/sessions')
    expect(screen.queryByRole('link', { name: 'Ask' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Sessions' })).toHaveAttribute(
      'href',
      '/sessions',
    )
    expect(screen.getByRole('link', { name: 'Sessions' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    expect(screen.getByRole('link', { name: 'Search' })).toHaveAttribute('href', '/search')
    expect(screen.getByRole('link', { name: 'Watchlist' })).toHaveAttribute(
      'href',
      '/watchlist',
    )
    expect(screen.getByRole('link', { name: 'Jobs' })).toHaveAttribute('href', '/jobs')
  })

  it('keeps Sessions current on a catalog session', () => {
    renderNav('Investor', '/sessions/sess-1')
    expect(screen.getByRole('link', { name: 'Sessions' })).toHaveClass('nav-tab-active')
    expect(screen.getByRole('link', { name: 'Search' })).not.toHaveClass('nav-tab-active')
  })

  it('keeps Sessions current on a listing thread', () => {
    renderNav('Investor', '/listings/lst-1/thread')
    expect(screen.getByRole('link', { name: 'Sessions' })).toHaveClass('nav-tab-active')
    expect(screen.getByRole('link', { name: 'Search' })).not.toHaveClass('nav-tab-active')
  })

  it('keeps Sources on the broker nav', () => {
    renderNav('Broker', '/desk/listings')
    expect(screen.getByRole('link', { name: 'Sources' })).toHaveAttribute(
      'href',
      '/desk/sources',
    )
  })
})
