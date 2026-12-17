import { screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Route, Routes } from 'react-router-dom'

import { apiJson } from '@/api/client'
import { AdminSessionPage } from '@/features/admin/pages/AdminSessionPage'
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

const RAW_EMAIL = 'ada.lovelace@example.com'
const MASKED_USER = `Email [EMAIL] or call [PHONE] about tax.`
const MASKED_ASSISTANT = `Contact [EMAIL], [PHONE].`
const OTHER_ANSWER = 'unrelated answer'

describe('AdminSessionPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('GET /admin/sessions/{id} from route param and masks transcript', async () => {
    const sessionId = 'sess-event-1'
    mockedApiJson.mockResolvedValueOnce({
      messages: [
        { role: 'user', content: MASKED_USER },
        { role: 'assistant', content: MASKED_ASSISTANT },
      ],
    })

    renderWithProviders(
      <Routes>
        <Route
          path="/admin/sessions/:sessionId"
          element={<AdminSessionPage />}
        />
      </Routes>,
      {
        router: { initialEntries: [`/admin/sessions/${sessionId}`] },
      },
    )

    await waitFor(() => {
      expect(screen.getByTestId('session-messages')).toBeInTheDocument()
    })
    expect(screen.getByTestId('session-messages')).toHaveTextContent('[EMAIL]')
    expect(document.body.textContent).not.toContain(RAW_EMAIL)
    expect(document.body.textContent).not.toContain(OTHER_ANSWER)

    expect(mockedApiJson).toHaveBeenCalledWith(`/admin/sessions/${sessionId}`)
    for (const call of mockedApiJson.mock.calls) {
      expect(String(call[0])).not.toMatch(/^\/ui/)
    }
  })
})