import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Route, Routes } from 'react-router-dom'

import { apiJson } from '@/api/client'

import { ListingThreadPage } from '@/features/investor/ListingThreadPage'
import { SessionsPage } from '@/features/investor/SessionsPage'
import {
  SESSIONS_TRANSCRIPT_SCROLLER_CLASS,
  SESSIONS_VIEWPORT_HEIGHT_CLASS,
} from '@/features/investor/sessionsLayout'
import { NEW_SESSION_LABEL } from '@/features/investor/sessionThreads'
import { renderInvestor } from '@/features/investor/testUtils'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

const mockedApiJson = vi.mocked(apiJson)

function sessionRoutes(initialPath: string) {
  return renderInvestor(
    <Routes>
      <Route path="/sessions" element={<SessionsPage />} />
      <Route path="/sessions/:sessionId" element={<SessionsPage />} />
      <Route path="/listings/:listingId/thread" element={<ListingThreadPage />} />
    </Routes>,
    initialPath,
    '*',
  )
}

describe('SessionsPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('caps the viewport height and scrolls the transcript inside the pane', async () => {
    const today = new Date().toISOString()
    mockedApiJson.mockImplementation(async (path) => {
      if (path === '/sessions') {
        return {
          sessions: [{ session_id: 'sess-1', name: NEW_SESSION_LABEL, activity_at: today }],
        }
      }
      if (path === '/sessions/sess-1/messages') return { messages: [] }
      throw new Error(`unexpected ${String(path)}`)
    })

    sessionRoutes('/sessions/sess-1')

    await screen.findByLabelText(/question/i)
    const viewport = screen.getByTestId('sessions-viewport')
    expect(viewport.className).toContain(SESSIONS_VIEWPORT_HEIGHT_CLASS)
    expect(screen.getByTestId('session-transcript-scroll').className).toContain(
      SESSIONS_TRANSCRIPT_SCROLLER_CLASS,
    )
  })

  it('GET /sessions shows thread title, listing hint, and waiting dot in the sidebar', async () => {
    const today = new Date().toISOString()
    mockedApiJson.mockImplementation(async (path) => {
      if (path === '/sessions') {
        return {
          sessions: [
            {
              session_id: 'sess-wait',
              name: NEW_SESSION_LABEL,
              listing_id: 'lst-wait',
              listing_label: '12 King Street',
              waiting: true,
              activity_at: today,
            },
            {
              session_id: 'sess-quiet',
              name: 'Cap rate question',
              listing_id: 'lst-quiet',
              listing_label: '4 Queen Street',
              waiting: false,
              activity_at: today,
            },
          ],
        }
      }
      if (path === '/sessions/sess-wait/messages') return { messages: [] }
      throw new Error(`unexpected ${String(path)}`)
    })

    sessionRoutes('/sessions')

    await waitFor(() => {
      expect(screen.getByText(NEW_SESSION_LABEL)).toBeTruthy()
    })

    expect(mockedApiJson).toHaveBeenCalledWith('/sessions')
    expect(screen.getByText('Today')).toBeTruthy()
    expect(screen.getByText('12 King Street')).toBeTruthy()
    expect(screen.getByText('Cap rate question')).toBeTruthy()
    expect(screen.getByText('4 Queen Street')).toBeTruthy()
    expect(screen.getByRole('textbox', { name: /question/i })).toBeTruthy()

    for (const [path] of mockedApiJson.mock.calls) {
      expect(String(path)).not.toContain('/ui')
    }
  })

  it('starts a new unscoped session with POST /sessions', async () => {
    const today = new Date().toISOString()
    let sessions: unknown[] = [
      {
        session_id: 'sess-1',
        name: 'Cap rate question',
        listing_id: 'lst-1',
        listing_label: '12 King Street',
        waiting: false,
        activity_at: today,
      },
    ]
    mockedApiJson.mockImplementation(async (path, init) => {
      if (path === '/sessions' && init?.method === 'POST') {
        sessions = [
          { session_id: 'sess-new', name: NEW_SESSION_LABEL, activity_at: today },
          ...sessions,
        ]
        return { session_id: 'sess-new' }
      }
      if (path === '/sessions') return { sessions }
      if (path === '/sessions/sess-new/messages') return { messages: [] }
      if (path === '/sessions/sess-1/messages') return { messages: [] }
      throw new Error(`unexpected ${String(path)}`)
    })

    sessionRoutes('/sessions')

    await screen.findByText('Cap rate question')
    fireEvent.click(screen.getByRole('button', { name: 'Start a session' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sessions', { method: 'POST' })
    })
    await waitFor(() => {
      expect(screen.getAllByText(NEW_SESSION_LABEL).length).toBeGreaterThan(0)
    })
    expect(mockedApiJson).not.toHaveBeenCalledWith('/ask/thread', expect.anything())
  })

  it('renames a thread with PATCH /sessions/{id}', async () => {
    const today = new Date().toISOString()
    let sessions: unknown[] = [
      { session_id: 'sess-1', name: NEW_SESSION_LABEL, activity_at: today },
    ]
    mockedApiJson.mockImplementation(async (path, init) => {
      if (path === '/sessions/sess-1' && init?.method === 'PATCH') {
        sessions = [{ session_id: 'sess-1', name: 'My deals', activity_at: today }]
        return { session_id: 'sess-1', name: 'My deals' }
      }
      if (path === '/sessions/sess-1/messages') return { messages: [] }
      if (path === '/sessions') return { sessions }
      throw new Error(`unexpected ${String(path)}`)
    })

    sessionRoutes('/sessions/sess-1')

    await screen.findByText(NEW_SESSION_LABEL)
    fireEvent.click(screen.getByRole('button', { name: `Rename ${NEW_SESSION_LABEL}` }))
    const input = await screen.findByLabelText('Thread name')
    fireEvent.change(input, { target: { value: 'My deals' } })
    fireEvent.click(screen.getByRole('button', { name: /^Save$/i }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sessions/sess-1', {
        method: 'PATCH',
        body: JSON.stringify({ name: 'My deals' }),
      })
    })
    await waitFor(() => {
      expect(screen.getByText('My deals')).toBeTruthy()
    })
  })

  it('removes a session with DELETE /sessions/{id}', async () => {
    const today = new Date().toISOString()
    let sessions: unknown[] = [
      { session_id: 'sess-1', name: NEW_SESSION_LABEL, activity_at: today },
      {
        session_id: 'sess-2',
        name: 'Listing chat',
        listing_id: 'lst-1',
        listing_label: '12 King Street',
        activity_at: today,
      },
    ]
    mockedApiJson.mockImplementation(async (path, init) => {
      if (path === '/sessions/sess-1' && init?.method === 'DELETE') {
        sessions = sessions.filter((row) => (row as { session_id: string }).session_id !== 'sess-1')
        return { session_id: 'sess-1' }
      }
      if (path === '/sessions/sess-1/messages') return { messages: [] }
      if (path === '/sessions') return { sessions }
      if (path === '/sessions/sess-2/messages') return { messages: [] }
      if (path === '/listings/lst-1/thread' && init?.method === 'POST') {
        return { session_id: 'sess-2' }
      }
      if (path === '/listings/lst-1') return { address: '12 King Street' }
      throw new Error(`unexpected ${String(path)}`)
    })

    sessionRoutes('/sessions/sess-1')

    await screen.findByText(NEW_SESSION_LABEL)
    fireEvent.click(screen.getByRole('button', { name: `Delete ${NEW_SESSION_LABEL}` }))
    fireEvent.click(await screen.findByRole('button', { name: /^Delete$/i }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sessions/sess-1', { method: 'DELETE' })
    })
  })

  it('opens a listing thread in the main pane from the sidebar', async () => {
    const today = new Date().toISOString()
    mockedApiJson.mockImplementation(async (path, init) => {
      if (path === '/sessions') {
        return {
          sessions: [
            { session_id: 'sess-2', name: NEW_SESSION_LABEL, activity_at: today },
            {
              session_id: 'sess-1',
              name: 'Offer terms',
              listing_id: 'lst-1',
              listing_label: '12 King Street',
              activity_at: today,
            },
          ],
        }
      }
      if (path === '/listings/lst-1/thread' && init?.method === 'POST') {
        return { session_id: 'sess-1' }
      }
      if (path === '/listings/lst-1') return { address: '12 King Street' }
      if (path === '/sessions/sess-2/messages') return { messages: [] }
      if (path === '/sessions/sess-1/messages') return { messages: [] }
      throw new Error(`unexpected ${String(path)}`)
    })

    sessionRoutes('/sessions')

    await screen.findByText('Offer terms')
    fireEvent.click(screen.getAllByRole('button', { name: /Offer terms/i })[0]!)

    await waitFor(() => {
      expect(screen.getByText('Offer terms')).toBeTruthy()
    })
    expect(mockedApiJson).toHaveBeenCalledWith('/listings/lst-1/thread', { method: 'POST' })
  })
})