import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Provider } from 'react-redux'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi, beforeEach } from 'vitest'

import { ApiError, apiJson } from '@/api/client'
import { authSlice } from '@/app/authSlice'
import { configureStore } from '@reduxjs/toolkit'

import { SignInPage } from './SignInPage'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

const mockedApiJson = vi.mocked(apiJson)

function renderSignIn() {
  const store = configureStore({
    reducer: { auth: authSlice.reducer },
  })
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false } },
  })
  const view = render(
    <Provider store={store}>
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <SignInPage />
        </MemoryRouter>
      </QueryClientProvider>
    </Provider>,
  )
  return { store, ...view }
}

describe('SignInPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('POSTs /login with form body and stores username and role on success', async () => {
    mockedApiJson.mockResolvedValueOnce({
      username: 'broker1',
      role: 'broker',
    })

    const { store } = renderSignIn()

    fireEvent.change(screen.getByLabelText(/username/i), {
      target: { value: 'broker1' },
    })
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'secret' },
    })
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledTimes(1)
    })

    const [path, init] = mockedApiJson.mock.calls[0]!
    expect(path).toBe('/login')
    expect(path).not.toBe('/ui')
    expect(init?.method).toBe('POST')
    expect(init?.headers).toMatchObject({
      'Content-Type': 'application/x-www-form-urlencoded',
    })
    expect(String(init?.body)).toBe(
      new URLSearchParams({ username: 'broker1', password: 'secret' }).toString(),
    )

    await waitFor(() => {
      expect(store.getState().auth).toEqual({
        username: 'broker1',
        role: 'broker',
      })
    })
  })

  it('shows the API password error instead of a tool failure', async () => {
    mockedApiJson.mockRejectedValueOnce(
      new ApiError('unknown user', 401, { error: 'unknown user' }),
    )

    renderSignIn()
    fireEvent.change(screen.getByLabelText(/username/i), {
      target: { value: 'bench-investor' },
    })
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'wrong' },
    })
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Unknown username or password.')
    expect(alert).not.toHaveTextContent('The tool failed')
  })

  it('says the service was unreachable when login comes back 502', async () => {
    mockedApiJson.mockRejectedValueOnce(new ApiError('Request failed (502)', 502))

    renderSignIn()
    fireEvent.change(screen.getByLabelText(/username/i), {
      target: { value: 'bench-investor' },
    })
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'wrong' },
    })
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Sign-in could not reach the service.')
    expect(alert).not.toHaveTextContent('The tool failed')
  })
})