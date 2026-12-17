import { screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiJson } from '@/api/client'

import { WatchlistPage } from '@/features/investor/WatchlistPage'
import { renderInvestor } from '@/features/investor/testUtils'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

const mockedApiJson = vi.mocked(apiJson)

const card = {
  id: 'lst-1',
  address: '1 Main St',
  city: 'Austin',
  price: 100,
  noi: null,
  cap_rate: null,
  size: null,
  as_of: null,
}

describe('WatchlistPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('loads each saved card and marks a missing listing once', async () => {
    mockedApiJson.mockImplementation(async (path) => {
      if (path === '/watchlist') return { listing_ids: ['lst-1', 'lst-1', 'lst-gone'] }
      if (path === '/listings/lst-1') return card
      if (path === '/listings/lst-gone') throw new ApiError('not found', 404)
      throw new Error(`unexpected ${path}`)
    })

    renderInvestor(<WatchlistPage />)

    await waitFor(() => {
      expect(screen.getByText('1 Main St')).toBeTruthy()
    })
    expect(mockedApiJson).toHaveBeenCalledWith('/watchlist')
    expect(mockedApiJson).toHaveBeenCalledWith('/listings/lst-1')
    expect(screen.getAllByText('1 Main St')).toHaveLength(1)
    expect(screen.getByText(/no longer in the catalog/i)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /remove/i })).toBeNull()

    for (const [path] of mockedApiJson.mock.calls) {
      expect(String(path)).not.toContain('/ui')
    }
  })
})
