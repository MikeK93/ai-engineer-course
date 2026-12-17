import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'
import { UsersPage } from '@/features/admin/pages/UsersPage'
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

describe('UsersPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('lists accounts and opens the create form', async () => {
    mockedApiJson.mockResolvedValueOnce({
      users: [
        { id: 'u-ada', username: 'ada', role: 'Investor' },
        { id: 'u-bro', username: 'r.chen', role: 'Broker' },
      ],
    })

    const user = userEvent.setup()
    renderWithProviders(<UsersPage />)

    expect(await screen.findByRole('link', { name: 'ada' })).toHaveAttribute(
      'href',
      '/admin/users/u-ada',
    )
    expect(screen.getByRole('table').closest('.users-table-scroll')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'r.chen' })).toHaveAttribute(
      'href',
      '/admin/users/u-bro',
    )
    expect(screen.getByText('Investor')).toBeInTheDocument()
    expect(screen.queryByLabelText(/password/i)).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'New user' }))
    expect(screen.getByLabelText(/username/i)).toBeInTheDocument()

    mockedApiJson.mockResolvedValueOnce({ username: 'new', role: 'Admin' })
    mockedApiJson.mockResolvedValueOnce({ users: [] })
    await user.type(screen.getByLabelText(/username/i), 'new')
    await user.type(screen.getByLabelText(/password/i), 'secret')
    await user.click(screen.getByRole('button', { name: /create user/i }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/users', {
        method: 'POST',
        body: JSON.stringify({
          username: 'new',
          password: 'secret',
          role: 'Investor',
        }),
      })
    })
  })
})
