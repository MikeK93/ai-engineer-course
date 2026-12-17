import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Route, Routes } from 'react-router-dom'

import { ApiError, apiJson } from '@/api/client'
import { UserDetailPage } from '@/features/admin/pages/UserDetailPage'
import { renderWithProviders } from '@/features/admin/test/render'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
    apiFetch: vi.fn(),
  }
})

const mockedApiJson = vi.mocked(apiJson)

const limits = {
  rate: { limit: 60, remaining: 41, window_seconds: 60 },
  budget: { spent_usd: 1.5, cap_usd: 10, key_usd: 0.5, browser_usd: 1 },
}

const detail = {
  id: 'bench-investor',
  username: 'bench-investor',
  role: 'Investor' as const,
  sessions: [],
  saved: [],
  limits,
}

function renderUser() {
  return renderWithProviders(
    <Routes>
      <Route path="/admin/users/:userId" element={<UserDetailPage />} />
    </Routes>,
    { router: { initialEntries: ['/admin/users/bench-investor'] } },
  )
}

describe('UserDetailPage password reset', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('posts the new password and confirms on the page without naming it', async () => {
    const next = 'fresh-secret'
    mockedApiJson.mockImplementation(async (path: string) => {
      if (String(path).includes('/password')) return undefined
      return detail
    })

    const user = userEvent.setup()
    renderUser()

    expect(await screen.findByRole('heading', { name: 'bench-investor' })).toBeInTheDocument()
    const role = screen.getByText('Investor')
    const resetHeading = screen.getByRole('heading', { name: 'Reset password' })
    const sessions = screen.getByRole('heading', { name: 'Sessions' })
    expect(
      role.compareDocumentPosition(resetHeading) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    expect(
      resetHeading.compareDocumentPosition(sessions) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()

    await user.type(screen.getByLabelText(/new password/i), next)
    await user.click(screen.getByRole('button', { name: 'Reset password' }))

    await waitFor(() => {
      expect(screen.getByText('Password updated.')).toBeInTheDocument()
    })
    expect(screen.getByText('Password updated.')).not.toHaveTextContent(next)
    expect(screen.getByLabelText(/new password/i)).toHaveValue('')
    expect(mockedApiJson).toHaveBeenCalledWith('/admin/users/bench-investor/password', {
      method: 'POST',
      body: JSON.stringify({ password: next }),
    })
    for (const call of mockedApiJson.mock.calls) {
      expect(String(call[0])).not.toBe('/users')
    }
  })

  it('shows the human error sentence and does not name the password', async () => {
    const next = 'fresh-secret'
    mockedApiJson.mockImplementation(async (path: string) => {
      if (String(path).includes('/password')) {
        throw new ApiError('password required', 400, { error: 'password required' })
      }
      return detail
    })

    const user = userEvent.setup()
    renderUser()
    await screen.findByLabelText(/new password/i)
    await user.type(screen.getByLabelText(/new password/i), next)
    await user.click(screen.getByRole('button', { name: 'Reset password' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('That request could not be accepted.')
    expect(alert).not.toHaveTextContent(next)
    expect(screen.queryByText('Password updated.')).not.toBeInTheDocument()
  })

  it('disables the button with a resetting label while the request is in flight', async () => {
    let release: (value: void) => void = () => {}
    const pending = new Promise<void>((resolve) => {
      release = resolve
    })
    mockedApiJson.mockImplementation((path: string) => {
      if (String(path).includes('/password')) return pending
      return Promise.resolve(detail)
    })

    const user = userEvent.setup()
    renderUser()
    await screen.findByLabelText(/new password/i)
    await user.type(screen.getByLabelText(/new password/i), 'fresh-secret')
    await user.click(screen.getByRole('button', { name: 'Reset password' }))

    expect(await screen.findByRole('button', { name: 'Resetting…' })).toBeDisabled()
    expect(screen.queryByText('Password updated.')).not.toBeInTheDocument()
    release()
    await waitFor(() => {
      expect(screen.getByText('Password updated.')).toBeInTheDocument()
    })
  })

  it('shows rate and budget for an investor and posts refresh or revoke', async () => {
    mockedApiJson.mockResolvedValue(detail)
    const user = userEvent.setup()
    renderUser()

    expect(await screen.findByText('41 of 60 requests left')).toBeInTheDocument()
    expect(
      screen.getByText('$1.50 of $10.00 used today ($0.50 key, $1.00 browser)'),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Refresh submissions' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Refresh rate limit' }))
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(
        '/admin/users/bench-investor/limits/rate/refresh',
        { method: 'POST' },
      )
    })

    await user.click(screen.getByRole('button', { name: 'Revoke key budget' }))
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(
        '/admin/users/bench-investor/limits/budget/revoke',
        { method: 'POST' },
      )
    })
  })

  it('shows a broker submission allowance and can revoke it', async () => {
    mockedApiJson.mockResolvedValue({
      ...detail,
      id: 'bench-broker',
      username: 'bench-broker',
      role: 'Broker',
      limits: {
        ...limits,
        submissions: { used: 10, cap: 10, revoked: false },
      },
    })
    const user = userEvent.setup()
    renderWithProviders(
      <Routes>
        <Route path="/admin/users/:userId" element={<UserDetailPage />} />
      </Routes>,
      { router: { initialEntries: ['/admin/users/bench-broker'] } },
    )

    expect(
      await screen.findByText('10 of 10 used today. Resets at 00:00 UTC.'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Revoke submissions' }))
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(
        '/admin/users/bench-broker/limits/submissions/revoke',
        { method: 'POST' },
      )
    })
  })
})

describe('UserDetailPage broker listings', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  const brokerListing = {
    id: 'lst-broker-1',
    broker_id: 'brk-1',
    address: '',
    city: '',
    price: null,
    noi: null,
    cap_rate: null,
    size: null,
    as_of: null,
    source_id: 'src-long-id',
    source_locator: 'offering.pdf',
    published: false,
    property_type: null,
    deal_type: null,
    region: null,
  }

  const brokerDetail = {
    id: 'bench-broker',
    username: 'bench-broker',
    role: 'Broker' as const,
    sessions: [],
    listings: [brokerListing],
  }

  function renderBrokerUser() {
    return renderWithProviders(
      <Routes>
        <Route path="/admin/users/:userId" element={<UserDetailPage />} />
      </Routes>,
      { router: { initialEntries: ['/admin/users/bench-broker'] } },
    )
  }

  it('renders the shared listings columns and a source document link', async () => {
    mockedApiJson.mockResolvedValue(brokerDetail)

    renderBrokerUser()

    await screen.findByRole('heading', { name: 'Listings' })
    expect(screen.getByRole('columnheader', { name: 'Property type' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Cap rate' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Source' })).toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: 'Address' })).toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: 'Status' })).toBeInTheDocument()
    const thinOnly =
      screen.queryAllByRole('columnheader').length === 3 &&
      !screen.queryByRole('columnheader', { name: 'Source' })
    expect(thinOnly).toBe(false)

    const addressLink = screen.getByRole('link', { name: 'Untitled listing' })
    expect(addressLink).toHaveAttribute('href', '/desk/listings/lst-broker-1')
    const sourceLink = screen.getByRole('link', { name: 'offering.pdf' })
    expect(sourceLink).toHaveAttribute('href', '/api/sources/src-long-id/document')
  })
})
