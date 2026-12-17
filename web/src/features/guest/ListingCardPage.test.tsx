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
  total_price: 1_500_000,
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
    expect(screen.getByText('$1,500,000')).toBeInTheDocument()
    expect(screen.getByText('Total price')).toBeInTheDocument()
    expect(screen.queryByText('Price')).not.toBeInTheDocument()
    expect(screen.getByText('Name')).toBeInTheDocument()
    expect(screen.getByText('Seller')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /save to watchlist/i })).not.toBeInTheDocument()
  })

  it('saves the listing for an investor and then offers to remove it', async () => {
    let saved = false
    vi.mocked(apiJson).mockImplementation(async (path, init) => {
      const method = init?.method ?? 'GET'
      if (path === '/listings/lst-austin' && method === 'GET') {
        return { ...card, name: 'Harbor Point', deal_type: 'sale' }
      }
      if (path === '/watchlist' && method === 'GET') {
        return { listing_ids: saved ? ['lst-austin'] : [] }
      }
      if (path === '/watchlist' && method === 'POST') {
        saved = true
        return { listing_id: 'lst-austin' }
      }
      if (path === '/watchlist/lst-austin' && method === 'DELETE') {
        saved = false
        return { listing_id: 'lst-austin' }
      }
      throw new Error(`unexpected ${method} ${String(path)}`)
    })

    renderListingCard('lst-austin', 'Investor')

    await waitFor(() => {
      expect(screen.getByText('1 Main St')).toBeInTheDocument()
    })
    expect(screen.getByText('Harbor Point')).toBeInTheDocument()
    expect(screen.getByText('Sale')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /save to watchlist/i }))

    expect(
      await screen.findByRole('button', { name: /remove from watchlist/i }),
    ).toBeInTheDocument()
    expect(apiJson).toHaveBeenCalledWith(
      '/watchlist',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ listing_id: 'lst-austin' }),
      }),
    )

    fireEvent.click(screen.getByRole('button', { name: /remove from watchlist/i }))
    await waitFor(() => {
      expect(apiJson).toHaveBeenCalledWith('/watchlist/lst-austin', {
        method: 'DELETE',
      })
    })
    expect(
      await screen.findByRole('button', { name: /save to watchlist/i }),
    ).toBeInTheDocument()
  })

  it('shows a dash for null total price, not $0', async () => {
    vi.mocked(apiJson).mockResolvedValue({
      ...card,
      total_price: null,
    })

    renderListingCard('lst-unpriced')

    await waitFor(() => {
      expect(screen.getByText('1 Main St')).toBeInTheDocument()
    })

    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
    expect(screen.queryByText('$0')).not.toBeInTheDocument()
  })

  it('formats a stored total price of zero as $0', async () => {
    vi.mocked(apiJson).mockResolvedValue({
      ...card,
      total_price: 0,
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