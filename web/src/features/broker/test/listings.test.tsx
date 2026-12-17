/// <reference types="vitest" />

import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'
import { ListingDetailPage } from '@/features/broker/ListingDetailPage'
import { ListingsPage } from '@/features/broker/ListingsPage'
import { expectNoUiApiCalls, renderBroker } from '@/features/broker/test/render'

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}))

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

const listing = {
  id: 'lst-1',
  broker_id: 'brk-1',
  address: '1 Main St',
  city: 'Austin',
  price: 100,
  noi: 10,
  cap_rate: 0.05,
  size: 1200,
  as_of: '2026-01',
  source_id: 'src-1',
  published: false,
}

const detailRoute = {
  route: '/desk/listings/lst-1',
  routePath: '/desk/listings/:listingId',
} as const

describe('ListingsPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('loads broker listings from GET /desk/listings', async () => {
    mockedApiJson.mockResolvedValueOnce({ listings: [listing] })

    renderBroker(<ListingsPage />)

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings')
      expect(screen.getByText('1 Main St')).toBeInTheDocument()
      expect(screen.getByText('Austin')).toBeInTheDocument()
      expect(screen.getByText('Unpublished')).toBeInTheDocument()
    })
    expectNoUiApiCalls(mockedApiJson)
  })
})

describe('ListingDetailPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('opens a listing and saves card fields via POST /desk/listings/{id}', async () => {
    mockedApiJson
      .mockResolvedValueOnce(listing)
      .mockResolvedValueOnce({ sent: [] })
      .mockResolvedValueOnce({ ...listing, price: 9 })
      .mockResolvedValueOnce({ ...listing, price: 9 })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings/lst-1')
      expect(screen.getByLabelText('Price')).toBeInTheDocument()
    })
    expect(screen.getByText('Austin')).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Address' })).not.toBeInTheDocument()

    const price = screen.getByLabelText('Price')
    fireEvent.change(price, { target: { value: '9' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save card' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings/lst-1', {
        method: 'POST',
        body: JSON.stringify({
          price: 9,
          noi: 10,
          cap_rate: 0.05,
          size: 1200,
          as_of: '2026-01',
        }),
      })
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('publishes via POST /desk/listings/{id}/publish', async () => {
    mockedApiJson
      .mockResolvedValueOnce(listing)
      .mockResolvedValueOnce({ sent: [] })
      .mockResolvedValueOnce({ ...listing, published: true })
      .mockResolvedValueOnce({ ...listing, published: true })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => screen.getByRole('button', { name: 'Publish' }))
    fireEvent.click(screen.getByRole('button', { name: 'Publish' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings/lst-1/publish', {
        method: 'POST',
      })
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('unpublishes via POST /desk/listings/{id}/unpublish', async () => {
    mockedApiJson
      .mockResolvedValueOnce({ ...listing, published: true })
      .mockResolvedValueOnce({ sent: [] })
      .mockResolvedValueOnce({ ...listing, published: false })
      .mockResolvedValueOnce({ ...listing, published: false })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => screen.getByRole('button', { name: 'Unpublish' }))
    fireEvent.click(screen.getByRole('button', { name: 'Unpublish' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(
        '/desk/listings/lst-1/unpublish',
        { method: 'POST' },
      )
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('reads sent rows from GET /desk/listings/{id}/sent', async () => {
    mockedApiJson
      .mockResolvedValueOnce(listing)
      .mockResolvedValueOnce({
        sent: [
          {
            listing_id: 'lst-1',
            tool: 'request_more_details',
            arguments: { title: 'roof' },
          },
        ],
      })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings/lst-1/sent')
      expect(screen.getByText('request_more_details')).toBeInTheDocument()
      expect(screen.getByText('{"title":"roof"}')).toBeInTheDocument()
    })
    expect(
      screen.queryByRole('button', { name: /reply/i }),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /close/i }),
    ).not.toBeInTheDocument()
    expectNoUiApiCalls(mockedApiJson)
  })
})