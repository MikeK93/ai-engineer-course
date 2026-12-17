import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'

import { SessionThreadChat } from '@/features/investor/SessionThreadChat'
import { rememberTurnTools } from '@/features/investor/turnToolsMemory'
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

describe('SessionThreadChat', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
    mockedConsume.mockReset()
    mockedApiJson.mockImplementation(async (path) => {
      if (path === '/sessions/sess-1/messages') {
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

  it('continues a session on POST /sessions/{id}/ask', async () => {
    let answered = false
    mockedApiJson.mockImplementation(async (path) => {
      if (path === '/sessions/sess-1/messages') {
        if (answered) {
          return {
            messages: [
              { role: 'user', content: 'Earlier question' },
              { role: 'assistant', content: 'Earlier answer' },
              { role: 'user', content: 'Tacoma, under $5M' },
              { role: 'assistant', content: 'The price is 2.' },
            ],
          }
        }
        return {
          messages: [
            { role: 'user', content: 'Earlier question' },
            { role: 'assistant', content: 'Earlier answer' },
          ],
        }
      }
      throw new Error(`unexpected ${String(path)}`)
    })
    mockedConsume.mockImplementation(async () => {
      answered = true
      return {
        draft: '',
        done: { stop: 'answer', answer: 'The price is 2.' },
        failed: null,
        tools: [],
      }
    })

    renderInvestor(
      <SessionThreadChat
        sessionId="sess-1"
        placeholder="Ask about the catalog in general"
        submitLabel="Ask"
        streamingLabel="Asking…"
        seededQuestion="Tacoma, under $5M"
      />,
    )

    const earlier = await screen.findByText('Earlier answer')
    expect(screen.getByText('Earlier question')).toBeTruthy()
    const question = screen.getByLabelText(/question/i)
    expect(
      earlier.compareDocumentPosition(question) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    await waitFor(() => {
      expect(screen.getByLabelText(/question/i)).toHaveValue('Tacoma, under $5M')
    })

    fireEvent.click(screen.getByRole('button', { name: /^ask$/i }))

    await waitFor(() => {
      expect(mockedConsume).toHaveBeenCalledWith(
        '/sessions/sess-1/ask',
        { question: 'Tacoma, under $5M' },
        undefined,
        expect.any(Object),
      )
    })

    expect(screen.getByText('The price is 2.')).toBeTruthy()
    expect(screen.getByText('Earlier answer')).toBeTruthy()
    expect(mockedApiJson).not.toHaveBeenCalledWith('/ask', expect.anything())
    for (const [path] of mockedApiJson.mock.calls) {
      expect(String(path)).not.toContain('/ui')
    }
  })

  it('shows stored tool rows above a past assistant answer', async () => {
    rememberTurnTools('sess-1', 0, [
      { id: 'call-1', name: 'search_corpus', status: 'ok', at: '10:30:04' },
      { id: 'call-2', name: 'search_corpus', status: 'ok', at: '10:30:06' },
    ])
    mockedApiJson.mockImplementation(async (path) => {
      if (path === '/sessions/sess-1/messages') {
        return {
          messages: [
            { role: 'user', content: 'Kingston price?' },
            { role: 'assistant', content: 'The asking price is $1,189,900.' },
          ],
        }
      }
      throw new Error(`unexpected ${String(path)}`)
    })

    renderInvestor(
      <SessionThreadChat
        sessionId="sess-1"
        placeholder="Ask"
        submitLabel="Ask"
        streamingLabel="Asking…"
      />,
    )

    await waitFor(() => {
      expect(screen.getAllByText('Search corpus')).toHaveLength(2)
      expect(screen.getAllByText('Done')).toHaveLength(2)
      expect(screen.getByText('10:30:04')).toBeTruthy()
    })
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
              tools: [{ id: 'call-1', name: 'search_corpus', status: 'ok' }],
            })
          }
        }),
    )
    mockedApiJson.mockImplementation(async (path) => {
      if (path === '/sessions/sess-1/messages') return { messages: [] }
      throw new Error(`unexpected ${String(path)}`)
    })

    renderInvestor(
      <SessionThreadChat
        sessionId="sess-1"
        placeholder="Ask"
        submitLabel="Ask"
        streamingLabel="Asking…"
      />,
    )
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

  it('Try again resubmits the last question after max_steps', async () => {
    const partial =
      'Partial answer: stopped by max_steps.\nRetrieved chunks:\nremember: saved answer_style=concise'
    mockedConsume
      .mockResolvedValueOnce({
        draft: '',
        done: { stop: 'max_steps', answer: partial },
        failed: null,
        tools: [
          { id: 'call-1', name: 'remember', status: 'ok', detail: 'saved answer_style=concise' },
        ],
      })
      .mockResolvedValueOnce({
        draft: '',
        done: { stop: 'answer', answer: 'Done now.' },
        failed: null,
        tools: [],
      })
    mockedApiJson.mockImplementation(async (path) => {
      if (path === '/sessions/sess-1/messages') return { messages: [] }
      throw new Error(`unexpected ${String(path)}`)
    })

    renderInvestor(
      <SessionThreadChat
        sessionId="sess-1"
        placeholder="Ask"
        submitLabel="Ask"
        streamingLabel="Asking…"
      />,
    )
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^ask$/i })).toBeEnabled()
    })
    fireEvent.change(screen.getByLabelText(/question/i), {
      target: { value: 'Remind me the cost first' },
    })
    fireEvent.click(screen.getByRole('button', { name: /^ask$/i }))

    await waitFor(() => {
      expect(screen.getByText(/Stopped before finishing an answer/i)).toBeTruthy()
      expect(screen.queryByText(/Retrieved chunks/i)).toBeNull()
    })

    fireEvent.click(screen.getByRole('button', { name: /Try again/i }))

    await waitFor(() => {
      expect(mockedConsume).toHaveBeenLastCalledWith(
        '/sessions/sess-1/ask',
        { question: 'Remind me the cost first' },
        undefined,
        expect.any(Object),
      )
    })
  })
})