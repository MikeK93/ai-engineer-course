import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiJson } from '@/api/client'
import { renderListingCard } from '@/features/guest/test-utils'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

const card = {
  id: 'lst-austin',
  address: '1 Main St',
  city: 'Austin',
  price: 1_500_000,
  noi: 80_000,
  cap_rate: 0.08,
  size: 12_000,
  as_of: '2024-05-01',
}

describe('ListingCardPage', () => {
  beforeEach(() => {
    vi.mocked(apiJson).mockReset()
  })

  it('loads a published card from GET /listings/{id}', async () => {
    vi.mocked(apiJson).mockResolvedValue(card)

    renderListingCard('lst-austin')

    await waitFor(() => {
      expect(screen.getByText('1 Main St')).toBeInTheDocument()
    })

    expect(apiJson).toHaveBeenCalledWith('/listings/lst-austin')
    expect(screen.getAllByText('Austin').length).toBeGreaterThan(0)
    expect(screen.getByText('2024-05-01')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /save to watchlist/i })).not.toBeInTheDocument()
  })

  it('saves the listing for an investor', async () => {
    vi.mocked(apiJson).mockImplementation(async (path, init) => {
      if (path === '/listings/lst-austin' && !init?.method) return card
      if (path === '/watchlist' && init?.method === 'POST') {
        return { listing_id: 'lst-austin' }
      }
      throw new Error(`unexpected ${String(path)}`)
    })

    renderListingCard('lst-austin', 'Investor')

    await waitFor(() => {
      expect(screen.getByText('1 Main St')).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /save to watchlist/i }))

    await waitFor(() => {
      expect(apiJson).toHaveBeenCalledWith(
        '/watchlist',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ listing_id: 'lst-austin' }),
        }),
      )
    })
  })

  it('shows a dash for null price, not $0', async () => {
    vi.mocked(apiJson).mockResolvedValue({
      ...card,
      price: null,
    })

    renderListingCard('lst-unpriced')

    await waitFor(() => {
      expect(screen.getByText('1 Main St')).toBeInTheDocument()
    })

    expect(screen.getByText('—')).toBeInTheDocument()
    expect(screen.queryByText('$0')).not.toBeInTheDocument()
  })

  it('formats a stored price of zero as $0', async () => {
    vi.mocked(apiJson).mockResolvedValue({
      ...card,
      price: 0,
    })

    renderListingCard('lst-free')

    await waitFor(() => {
      expect(screen.getByText('1 Main St')).toBeInTheDocument()
    })

    expect(screen.getByText('$0')).toBeInTheDocument()
  })

  it('shows the API error for missing or unpublished listings', async () => {
    vi.mocked(apiJson).mockRejectedValue(new ApiError('not found', 404))

    renderListingCard('lst-hidden')

    await waitFor(() => {
      expect(screen.getByText(/not in the catalog/i)).toBeInTheDocument()
    })

    expect(screen.queryByText('1 Main St')).not.toBeInTheDocument()
  })
})