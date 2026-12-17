import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'

import { AskPage } from '@/features/investor/AskPage'
import { consumeSseAsk } from '@/features/investor/sse'
import type { SseAskHandlers } from '@/features/investor/sse'
import { renderInvestor } from '@/features/investor/testUtils'

vi.mock('@/features/investor/sse', () => ({
  consumeSseAsk: vi.fn(),
}))

const mockedConsume = vi.mocked(consumeSseAsk)

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

const mockedApiJson = vi.mocked(apiJson)

describe('AskPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
    mockedConsume.mockReset()
    mockedApiJson.mockImplementation(async (path, init) => {
      if (path === '/ask/thread' && init?.method === 'POST') {
        return { session_id: 'ask-1' }
      }
      if (path === '/sessions/ask-1/messages') {
        return {
          messages: [
            { role: 'user', content: 'Earlier question' },
            { role: 'assistant', content: 'Earlier answer' },
          ],
        }
      }
      throw new Error(`unexpected ${String(path)}`)
    })
    mockedConsume.mockResolvedValue({
      draft: '',
      done: { stop: 'answer', answer: 'The price is 2.' },
      failed: null,
      tools: [],
    })
  })

  it('opens one Ask session and continues it on POST /sessions/{id}/ask', async () => {
    renderInvestor(<AskPage />, '/ask?q=Tacoma%2C%20under%20%245M')

    expect(await screen.findByText('Earlier answer')).toBeTruthy()
    expect(screen.getByText('Earlier question')).toBeTruthy()
    await waitFor(() => {
      expect(screen.getByLabelText(/question/i)).toHaveValue('Tacoma, under $5M')
    })

    fireEvent.click(screen.getByRole('button', { name: /^ask$/i }))

    await waitFor(() => {
      expect(mockedConsume).toHaveBeenCalledWith(
        '/sessions/ask-1/ask',
        { question: 'Tacoma, under $5M' },
        undefined,
        expect.any(Object),
      )
    })

    expect(screen.getByText('Answer')).toBeTruthy()
    expect(screen.getByText('The price is 2.')).toBeTruthy()
    expect(screen.getByText('Earlier answer')).toBeTruthy()
    expect(mockedApiJson).not.toHaveBeenCalledWith(
      '/ask',
      expect.anything(),
    )
    for (const [path] of mockedApiJson.mock.calls) {
      expect(String(path)).not.toContain('/ui')
    }
  })

  it('shows the tool call, then the answer without the draft or the raw chunk id', async () => {
    const answer =
      'The asking price is $1,189,900, as of August 10, 2026 (source: [chunk id pdfs__1028_Johnson_Street_Listing_Brochure_1__compressed_2#f3b0711f1fe5ac88fec497ec0d07f02f83d540eab164555531e3de8290e1b46]).'
    let finishStream: ((handlers?: SseAskHandlers) => void) | undefined
    mockedConsume.mockImplementation(
      (_path, _body, _signal, handlers?: SseAskHandlers) =>
        new Promise((resolve) => {
          handlers?.onToolStart?.({ id: 'call-1', name: 'search_corpus' })
          finishStream = () => {
            handlers?.onToolResult?.({
              id: 'call-1',
              name: 'search_corpus',
              status: 'ok',
            })
            handlers?.onDraftDelta?.('The asking price is $1,189,900')
            resolve({
              draft: answer,
              done: { stop: 'answer', answer, unverified: true },
              failed: null,
              tools: [
                { id: 'call-1', name: 'search_corpus', status: 'ok' },
              ],
            })
          }
        }),
    )

    renderInvestor(<AskPage />)
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^ask$/i })).toBeEnabled()
    })
    fireEvent.change(screen.getByLabelText(/question/i), {
      target: { value: 'What is the asking price?' },
    })
    fireEvent.click(screen.getByRole('button', { name: /^ask$/i }))

    await waitFor(() => {
      expect(screen.getByText('Running')).toBeTruthy()
      expect(screen.getByText('Search corpus')).toBeTruthy()
      expect(screen.getByLabelText('Tool calls').querySelector('svg')).toBeTruthy()
    })

    finishStream?.()

    await waitFor(() => {
      expect(screen.getByText('Done')).toBeTruthy()
      expect(screen.queryByText('Running')).toBeNull()
      expect(screen.queryByText('Draft')).toBeNull()
      expect(
        screen.getByText('1028 Johnson Street Listing Brochure 1 compressed 2'),
      ).toBeTruthy()
      expect(screen.queryByText(/pdfs__/)).toBeNull()
      expect(screen.getByText(/The asking price is \$1,189,900/)).toBeTruthy()
    })
  })
})
