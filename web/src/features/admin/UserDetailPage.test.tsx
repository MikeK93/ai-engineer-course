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

const detail = {
  id: 'bench-investor',
  username: 'bench-investor',
  role: 'Investor' as const,
  sessions: [],
  saved: [],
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
})
