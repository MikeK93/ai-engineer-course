import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'
import { CreateUserPage } from '@/features/admin/pages/CreateUserPage'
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

describe('CreateUserPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('POST /users and shows username and role without any API key', async () => {
    const secretKeyHash = 'sk-live-super-secret-key-hash-value'
    mockedApiJson.mockResolvedValueOnce({
      username: 'ada',
      role: 'Investor',
    })

    const user = userEvent.setup()
    renderWithProviders(<CreateUserPage />)

    await user.type(screen.getByLabelText(/username/i), 'ada')
    await user.type(screen.getByLabelText(/password/i), 'ada-secret')
    await user.selectOptions(screen.getByLabelText(/role/i), 'Investor')
    await user.click(screen.getByRole('button', { name: /create user/i }))

    await waitFor(() => {
      expect(screen.getByTestId('created-username')).toHaveTextContent('ada')
    })
    expect(screen.getByTestId('created-role')).toHaveTextContent('Investor')
    expect(document.body.textContent).not.toContain(secretKeyHash)
    expect(document.body.textContent?.toLowerCase()).not.toContain('key_hash')

    expect(mockedApiJson).toHaveBeenCalledTimes(1)
    expect(mockedApiJson).toHaveBeenCalledWith('/users', {
      method: 'POST',
      body: JSON.stringify({
        username: 'ada',
        password: 'ada-secret',
        role: 'Investor',
      }),
    })
    for (const call of mockedApiJson.mock.calls) {
      expect(String(call[0])).not.toMatch(/^\/ui/)
    }
  })
})