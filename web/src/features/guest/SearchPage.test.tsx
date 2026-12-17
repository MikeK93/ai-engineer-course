import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiJson } from '@/api/client'
import { SearchPage } from '@/features/guest/SearchPage'
import { renderGuestRoute } from '@/features/guest/test-utils'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

const publishedOnly = {
  listings: [
    {
      id: 'lst-austin',
      address: '1 Main St',
      city: 'Austin',
      price: 1_500_000,
      noi: 80_000,
      cap_rate: 0.08,
      size: 12_000,
      as_of: '2024-05-01',
    },
  ],
}

describe('SearchPage', () => {
  beforeEach(() => {
    vi.mocked(apiJson).mockReset()
    vi.mocked(apiJson).mockResolvedValue(publishedOnly)
  })

  it('loads published rows from GET /search and skips /ui', async () => {
    renderGuestRoute(<SearchPage />, '/search')

    expect(screen.getByRole('heading', { name: 'Start your search' })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(apiJson).not.toHaveBeenCalled()

    fireEvent.change(screen.getByRole('textbox', { name: 'Search query' }), {
      target: { value: 'Austin' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))

    await waitFor(() => {
      expect(screen.getByText('1 Main St')).toBeInTheDocument()
    })

    expect(apiJson).toHaveBeenCalledTimes(1)
    expect(apiJson).toHaveBeenCalledWith('/search?q=Austin')
    for (const [path] of vi.mocked(apiJson).mock.calls) {
      expect(path).not.toMatch(/\/ui\b/)
    }
    expect(screen.queryByText('lst-hidden')).not.toBeInTheDocument()
  })

  it('does not request the catalog or show an error on first visit', () => {
    vi.mocked(apiJson).mockRejectedValue(new ApiError('missing', 404))
    renderGuestRoute(<SearchPage />, '/search')

    expect(screen.getByRole('heading', { name: 'Start your search' })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByText('That was not found.')).not.toBeInTheDocument()
    expect(apiJson).not.toHaveBeenCalled()
  })

  it('shows the no-match card when a submitted search returns 404', async () => {
    vi.mocked(apiJson).mockRejectedValue(new ApiError('missing', 404))
    renderGuestRoute(<SearchPage />, '/search?q=Austin')

    expect(await screen.findByRole('heading', { name: 'No matches' })).toBeInTheDocument()
    expect(screen.getByText('Nothing published matches “Austin”.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByText('That was not found.')).not.toBeInTheDocument()
  })

  it('carries the typed text to Ask', () => {
    renderGuestRoute(<SearchPage />, '/search')

    fireEvent.change(screen.getByRole('textbox', { name: 'Search query' }), {
      target: { value: 'Tacoma, under $5M' },
    })

    expect(screen.getByRole('link', { name: 'Ask' })).toHaveAttribute(
      'href',
      '/sessions?q=Tacoma%2C%20under%20%245M',
    )
  })

  it('passes the query string to GET /search', async () => {
    renderGuestRoute(<SearchPage />, '/search?q=city+Austin')

    await waitFor(() => {
      expect(apiJson).toHaveBeenCalledWith(
        expect.stringMatching(/^\/search\?q=/),
      )
    })
  })

  it('shows an empty catalog card, and clears a query that matched nothing', async () => {
    vi.mocked(apiJson).mockResolvedValue({ listings: [] })
    renderGuestRoute(<SearchPage />, '/search?q=Austin')

    expect(await screen.findByRole('heading', { name: 'No matches' })).toBeInTheDocument()
    expect(screen.getByText('Nothing published matches “Austin”.')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Applied filters' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Clear search' }))

    expect(await screen.findByRole('heading', { name: 'Start your search' })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(apiJson).not.toHaveBeenCalledWith('/search')
  })

  it('sends price max, cap rate min, and size min as bounds', async () => {
    renderGuestRoute(<SearchPage />, '/search?q=Austin')

    fireEvent.change(screen.getByPlaceholderText('$'), { target: { value: '2000000' } })
    fireEvent.change(screen.getByPlaceholderText('%'), { target: { value: '8' } })
    fireEvent.change(screen.getByPlaceholderText('sq ft'), { target: { value: '12000' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))

    await waitFor(() => {
      expect(apiJson).toHaveBeenCalledWith(
        '/search?q=Austin+max+price+2000000+min+cap+rate+8%25+min+size+12000',
      )
    })
  })

  it('shows bound filters as price, cap rate, and size', async () => {
    vi.mocked(apiJson).mockResolvedValue({
      listings: publishedOnly.listings,
      filters: { max_price: 2_000_000, min_cap_rate: 0.08, min_size: 12_000, city: 'Austin' },
    })
    renderGuestRoute(<SearchPage />, '/search?q=under+%242M')

    expect(await screen.findByRole('region', { name: 'Applied filters' })).toBeInTheDocument()
    expect(screen.getByText('Price max $2,000,000')).toHaveClass('filter-chip')
    expect(screen.getByText('Cap rate min 8.00%')).toHaveClass('filter-chip')
    expect(screen.getByText('Size min 12,000 sf')).toHaveClass('filter-chip')
    expect(screen.getByText('City Austin')).toHaveClass('filter-chip')
  })

  it('shows applied filters as chips under the query', async () => {
    vi.mocked(apiJson).mockResolvedValue({
      listings: publishedOnly.listings,
      filters: { city: 'Austin', price: 1, note: 'raw-model-chatter' },
    })
    renderGuestRoute(<SearchPage />, '/search?q=one+dollar+office+in+Austin')

    expect(await screen.findByRole('region', { name: 'Applied filters' })).toBeInTheDocument()
    expect(screen.getByText('City Austin')).toHaveClass('filter-chip')
    expect(screen.getByText('Price $1')).toHaveClass('filter-chip')
    expect(screen.queryByText('raw-model-chatter')).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Search query' })).toHaveValue(
      'one dollar office in Austin',
    )
  })

  it('keeps only allowed characters in the catalog filters', () => {
    renderGuestRoute(<SearchPage />, '/search?q=Austin')

    const price = screen.getByPlaceholderText('$')
    fireEvent.change(price, { target: { value: '12a$' } })
    expect(price).toHaveValue('12')
    fireEvent.change(price, { target: { value: '12.5.9' } })
    expect(price).toHaveValue('12.59')

    const cap = screen.getByPlaceholderText('%')
    fireEvent.change(cap, { target: { value: '6b%' } })
    expect(cap).toHaveValue('6')
    fireEvent.change(cap, { target: { value: '6.25' } })
    expect(cap).toHaveValue('6.25')

    const size = screen.getByPlaceholderText('sq ft')
    fireEvent.change(size, { target: { value: '12a' } })
    expect(size).toHaveValue('12')
    fireEvent.change(size, { target: { value: '12.3' } })
    expect(size).toHaveValue('123')

    const city = screen.getByPlaceholderText('Any city')
    fireEvent.change(city, { target: { value: 'A'.repeat(81) } })
    expect(city).toHaveValue('A'.repeat(80))
    expect(city).toHaveProperty('maxLength', 80)
  })

  it('keeps cap rate within 0 to 100 and price at or under 10 billion', () => {
    renderGuestRoute(<SearchPage />, '/search?q=Austin')

    const cap = screen.getByPlaceholderText('%')
    fireEvent.change(cap, { target: { value: '0' } })
    expect(cap).toHaveValue('0')
    fireEvent.change(cap, { target: { value: '6.5' } })
    expect(cap).toHaveValue('6.5')
    fireEvent.change(cap, { target: { value: '100' } })
    expect(cap).toHaveValue('100')
    fireEvent.change(cap, { target: { value: '100.1' } })
    expect(cap).toHaveValue('100')
    fireEvent.change(cap, { target: { value: '101' } })
    expect(cap).toHaveValue('100')
    fireEvent.change(cap, { target: { value: '' } })
    expect(cap).toHaveValue('')
    fireEvent.change(cap, { target: { value: '101' } })
    expect(cap).toHaveValue('')

    const price = screen.getByPlaceholderText('$')
    fireEvent.change(price, { target: { value: '10000000000' } })
    expect(price).toHaveValue('10000000000')
    fireEvent.change(price, { target: { value: '10000000001' } })
    expect(price).toHaveValue('10000000000')
    fireEvent.change(price, { target: { value: '10000000000.1' } })
    expect(price).toHaveValue('10000000000')
    fireEvent.change(price, { target: { value: '' } })
    expect(price).toHaveValue('')
    fireEvent.change(price, { target: { value: '10000000001' } })
    expect(price).toHaveValue('')
  })

  it('cuts a long search paste at 200 and shows characters remaining', () => {
    renderGuestRoute(<SearchPage />, '/search?q=Austin')

    const query = screen.getByRole('textbox', { name: 'Search query' })
    expect(query).toHaveAttribute('id', 'q2')
    expect(query).toHaveProperty('maxLength', 200)
    expect(screen.getByText('194')).toBeInTheDocument()

    fireEvent.change(query, { target: { value: 'x'.repeat(250) } })
    expect(query).toHaveValue('x'.repeat(200))
    expect(screen.getByText('0')).toBeInTheDocument()

    fireEvent.change(query, { target: { value: 'y'.repeat(180) } })
    const low = screen.getByText('20')
    expect(low).toHaveClass('text-[#3c4248]')
    expect(low).not.toHaveClass('text-destructive')
  })
})