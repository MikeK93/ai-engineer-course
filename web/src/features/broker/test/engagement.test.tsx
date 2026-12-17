/// <reference types="vitest" />

import { screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'
import { EngagementPage } from '@/features/broker/EngagementPage'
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

describe('EngagementPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('shows four counts per listing from GET /desk/engagement', async () => {
    mockedApiJson
      .mockResolvedValueOnce({
        listings: [
          {
            listing_id: 'lst-1',
            saves: 1,
            threads: 2,
            requests: 3,
            offers: 4,
            investor_name: 'Ada',
            investor_id: 'inv-9',
          },
        ],
      })
      .mockResolvedValueOnce({
        listings: [{ id: 'lst-1', address: '1 Main St' }],
      })

    renderBroker(<EngagementPage />, { route: '/desk/engagement' })

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/engagement')
      expect(screen.getByText('1')).toBeInTheDocument()
      expect(screen.getByText('2')).toBeInTheDocument()
      expect(screen.getByText('3')).toBeInTheDocument()
      expect(screen.getByText('4')).toBeInTheDocument()
    })
    const listingLink = screen.getByRole('link', { name: /1 Main St/ })
    expect(listingLink).toHaveAttribute('href', '/desk/listings/lst-1')
    expect(listingLink).toHaveTextContent('lst-1')
    expect(screen.queryByText('Ada')).not.toBeInTheDocument()
    expect(screen.queryByText('inv-9')).not.toBeInTheDocument()
    expectNoUiApiCalls(mockedApiJson)
  })
})