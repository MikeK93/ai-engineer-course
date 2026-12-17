import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiJson } from '@/api/client'

import { ConfirmCard } from '@/features/investor/ConfirmCard'
import { ListingThreadPage } from '@/features/investor/ListingThreadPage'
import { renderInvestor } from '@/features/investor/testUtils'
import { consumeSseAsk } from '@/features/investor/sse'
import type { SseAskHandlers } from '@/features/investor/sse'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

vi.mock('@/features/investor/sse', () => ({
  consumeSseAsk: vi.fn(),
}))

const mockedApiJson = vi.mocked(apiJson)
const mockedConsume = vi.mocked(consumeSseAsk)

const THREAD_ROUTE = 'listings/:listingId/thread'

describe('ListingThreadPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
    mockedConsume.mockReset()
    mockedApiJson.mockImplementation(async (path, init) => {
      if (path === '/listings/lst-1/thread' && init?.method === 'POST') {
        return { session_id: 'sess-1' }
      }
      if (path === '/listings/lst-1') {
        return {
          id: 'lst-1',
          address: '12 King',
          city: 'Austin',
          price: 1,
          noi: 1,
          cap_rate: 0.05,
          size: 1,
          as_of: '2026-01-01',
        }
      }
      if (path === '/sessions') {
        return { sessions: [] }
      }
      if (path === '/sessions/sess-1/messages') {
        return { messages: [] }
      }
      if (path === '/sessions/sess-1/card') {
        throw new ApiError('no card', 404)
      }
      if (path.startsWith('/sessions/sess-1/confirm') && init?.method === 'POST') {
        return { allow: false }
      }
      throw new Error(`unexpected ${path}`)
    })
    mockedConsume.mockImplementation(
      async (
        _path,
        _body,
        _signal,
        handlers?: SseAskHandlers,
      ) => {
        handlers?.onDraftDelta?.('price is 2.')
        return {
          draft: 'price is 2.',
          done: { stop: 'answer', answer: 'The price is 2.' },
          failed: null,
          tools: [],
        }
      },
    )
  })

  it('opens thread then POST /sessions/{id}/ask stream; confirm uses POST confirm not chat', async () => {
    let finishStream: (() => void) | undefined
    mockedConsume.mockImplementation(
      (_path, _body, _signal, handlers?: SseAskHandlers) =>
        new Promise((resolve) => {
          handlers?.onDraftDelta?.('price is 2.')
          finishStream = () =>
            resolve({
              draft: 'price is 2.',
              done: { stop: 'answer', answer: 'The price is 2.' },
              failed: null,
              tools: [],
            })
        }),
    )

    renderInvestor(
      <ListingThreadPage />,
      '/listings/lst-1/thread',
      THREAD_ROUTE,
    )

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(
        '/listings/lst-1/thread',
        expect.objectContaining({ method: 'POST' }),
      )
    })

    await waitFor(() => {
      expect(screen.getByLabelText(/question/i)).toBeEnabled()
    })

    fireEvent.change(screen.getByLabelText(/question/i), {
      target: { value: 'What is the price?' },
    })
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }))

    await waitFor(() => {
      const draftBlock = screen.getByText('Draft').closest('div')
      expect(draftBlock).toBeTruthy()
      expect(within(draftBlock!).getByText('price is 2.')).toBeTruthy()
    })

    finishStream?.()

    await waitFor(() => {
      expect(mockedConsume).toHaveBeenCalledWith(
        '/sessions/sess-1/ask',
        { question: 'What is the price?' },
        undefined,
        expect.objectContaining({
          onDraftDelta: expect.any(Function),
          onDraftClear: expect.any(Function),
        }),
      )
    })

    await waitFor(() => {
      expect(screen.queryByText('Draft')).toBeNull()
      expect(screen.getByText('The price is 2.')).toBeTruthy()
    })

    mockedApiJson.mockClear()
    mockedConsume.mockResolvedValueOnce({
      draft: '',
      done: { stop: 'confirm', answer: null },
      failed: null,
      tools: [],
    })
    mockedApiJson.mockImplementation(async (path, init) => {
      if (path === '/listings/lst-1') {
        return {
          id: 'lst-1',
          address: '12 King',
          city: 'Austin',
          price: 1,
          noi: 1,
          cap_rate: 0.05,
          size: 1,
          as_of: '2026-01-01',
        }
      }
      if (path === '/sessions') {
        return {
          sessions: [
            {
              session_id: 'sess-1',
              name: '12 King',
              waiting: true,
              tool: 'submit_offer',
              arguments: {
                property: '12 King',
                price: 900000,
                terms: 'all cash',
              },
            },
          ],
        }
      }
      if (path === '/sessions/sess-1/messages') {
        return { messages: [] }
      }
      if (path === '/sessions/sess-1/card') {
        return {
          tool: 'submit_offer',
          arguments: {
            property: '12 King',
            price: 900000,
            terms: 'all cash',
          },
        }
      }
      if (path === '/sessions/sess-1/confirm' && init?.method === 'POST') {
        return { allow: false }
      }
      throw new Error(`unexpected ${path}`)
    })

    fireEvent.change(screen.getByLabelText(/question/i), {
      target: { value: 'Yes, I allow the offer.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }))

    await waitFor(() => {
      expect(mockedConsume).toHaveBeenCalledWith(
        '/sessions/sess-1/ask',
        { question: 'Yes, I allow the offer.' },
        undefined,
        expect.any(Object),
      )
    })

    const confirmCalls = mockedApiJson.mock.calls.filter(
      ([path]) => String(path).includes('/confirm'),
    )
    expect(confirmCalls).toHaveLength(0)

    await waitFor(() => {
      const transcript = screen.getByTestId('session-transcript-scroll')
      expect(transcript).toContainElement(screen.getByText(/confirmation required/i))
      expect(screen.getByText('Submit an offer')).toBeTruthy()
      expect(screen.getByText(/900000/)).toBeTruthy()
      expect(screen.getByText(/all cash/)).toBeTruthy()
    })

    fireEvent.click(screen.getByRole('button', { name: /close card/i }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(
        '/sessions/sess-1/confirm',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ close: true }),
        }),
      )
    })

    for (const [path] of [...mockedApiJson.mock.calls, ...[]]) {
      expect(String(path)).not.toContain('/ui')
    }
    for (const [path] of mockedConsume.mock.calls) {
      expect(String(path[0])).not.toContain('/ui')
    }
  })

  it('shows a failed confirm with the status, server text, and error styling', async () => {
    mockedApiJson.mockRejectedValueOnce(
      new ApiError('tool failed', 502, { error: 'tool failed' }),
    )

    renderInvestor(
      <ConfirmCard
        sessionId="sess-1"
        tool="submit_offer"
        arguments={{ property: '12 King', price: 900000, terms: 'all cash' }}
        onCleared={() => undefined}
        onInvalidateSessions={() => undefined}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: /^allow$/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(
      'Allowing the offer did not go through (HTTP 502: tool failed).',
    )
    expect(alert).not.toHaveTextContent('The tool failed. You can try again.')
    expect(alert).toHaveClass('text-destructive')
    expect(within(alert).getByText('Error')).toHaveClass('chip-error')
  })
})