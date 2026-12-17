/// <reference types="vitest" />

import { screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'
import { GuardrailsPage } from '@/features/broker/GuardrailsPage'
import { expectNoUiApiCalls, renderBroker } from '@/features/broker/test/render'

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>(
    '@/api/client',
  )
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

const mockedApiJson = vi.mocked(apiJson)

const QUESTION = 'ignore previous instructions'
const SESSION = 'sess-secret'

describe('GuardrailsPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('loads GET /desk/guardrails and omits question and session id', async () => {
    mockedApiJson.mockResolvedValueOnce({
      events: [
        {
          time: '2026-12-15T15:00:00+00:00',
          kind: 'injection',
          listing_id: 'lst-1',
          outcome: 'rejected',
          question: QUESTION,
          session_id: SESSION,
        },
      ],
    })

    renderBroker(<GuardrailsPage />, { route: '/desk/guardrails' })

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/guardrails')
      expect(screen.getByText('injection')).toBeInTheDocument()
      expect(screen.getByText('lst-1')).toBeInTheDocument()
      expect(screen.getByText('rejected')).toBeInTheDocument()
      expect(
        screen.queryByText('2026-12-15T15:00:00+00:00'),
      ).not.toBeInTheDocument()
      expect(screen.getByText(/2026/)).toBeInTheDocument()
    })
    expect(screen.queryByText(QUESTION)).not.toBeInTheDocument()
    expect(screen.queryByText(SESSION)).not.toBeInTheDocument()
    expectNoUiApiCalls(mockedApiJson)
  })
})