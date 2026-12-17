import { screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'

import { SessionsPage } from '@/features/investor/SessionsPage'
import { renderInvestor } from '@/features/investor/testUtils'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

const mockedApiJson = vi.mocked(apiJson)

function mockSessions(sessions: unknown[]) {
  mockedApiJson.mockImplementation(async (path, init) => {
    if (path === '/sessions') return { sessions }
    if (path === '/ask/thread' && init?.method === 'POST') {
      return { session_id: 'ask-1' }
    }
    if (path === '/sessions/ask-1/messages') return { messages: [] }
    throw new Error(`unexpected ${String(path)}`)
  })
}

describe('SessionsPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('GET /sessions shows listing name and waiting flag', async () => {
    mockSessions([
      {
        session_id: 'sess-wait',
        name: '12 King Street',
        waiting: true,
      },
      {
        session_id: 'sess-quiet',
        name: '4 Queen Street',
        waiting: false,
      },
    ])

    renderInvestor(<SessionsPage />)

    await waitFor(() => {
      expect(screen.getByText('12 King Street')).toBeTruthy()
    })

    expect(mockedApiJson).toHaveBeenCalledWith('/sessions')
    expect(screen.getByText('4 Queen Street')).toBeTruthy()
    expect(screen.getAllByText('waiting')).toHaveLength(1)

    for (const [path] of mockedApiJson.mock.calls) {
      expect(String(path)).not.toContain('/ui')
    }
  })

  it('starts a session with no listing and keeps listing threads on their route', async () => {
    mockSessions([
      { session_id: 'ask-1', name: 'Ask', ask: true },
      {
        session_id: 'sess-1',
        name: '12 King Street',
        listing_id: 'lst-1',
        waiting: false,
      },
    ])

    renderInvestor(<SessionsPage />)

    expect(await screen.findByLabelText(/question/i)).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Ask' })).toBeNull()
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(
        '/ask/thread',
        expect.objectContaining({ method: 'POST' }),
      )
    })
    expect(screen.getByRole('link', { name: '12 King Street' })).toHaveAttribute(
      'href',
      '/listings/lst-1/thread',
    )
    expect(screen.queryByRole('link', { name: /lst-1$/ })).toBeNull()
  })
})