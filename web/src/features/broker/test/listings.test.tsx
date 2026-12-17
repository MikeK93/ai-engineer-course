/// <reference types="vitest" />

import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'
import { formatJobTime } from '@/features/admin/jobTime'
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
  source_locator: 'brochure.pdf',
  published: false,
  property_type: 'industrial',
  deal_type: 'sale',
}

const detailRoute = {
  route: '/desk/listings/lst-1',
  routePath: '/desk/listings/:listingId',
} as const

const fullSaveBody = {
  name: null,
  deal_type: 'sale',
  property_type: 'industrial',
  type_other: null,
  total_price: null,
  size_sqft: null,
  condition: null,
  region: 'Texas',
  postal_code: null,
  amenities: null,
  seller: null,
  price: 9,
  noi: 10,
  cap_rate: 0.05,
  size: 1200,
  as_of: '2026-01',
}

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

  it('links a row without an address to the listing detail page', async () => {
    const bare = {
      ...listing,
      id: 'lst-empty',
      address: '',
      city: '',
      property_type: null,
      deal_type: null,
      region: null,
      price: null,
      cap_rate: null,
    }
    mockedApiJson.mockResolvedValueOnce({ listings: [bare] })

    renderBroker(<ListingsPage />)

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings')
      const link = screen.getByRole('link', { name: 'Untitled listing' })
      expect(link).toHaveAttribute('href', '/desk/listings/lst-empty')
    })
    const sourceLink = screen.getByRole('link', { name: 'brochure.pdf' })
    expect(sourceLink).toHaveAttribute('href', '/api/sources/src-1/document')
    expect(sourceLink).toHaveAttribute('target', '_blank')
    expectNoUiApiCalls(mockedApiJson)
  })

  it('shows the source locator as the document link, not the source id', async () => {
    mockedApiJson.mockResolvedValueOnce({ listings: [listing] })

    renderBroker(<ListingsPage />)

    await waitFor(() => {
      const sourceLink = screen.getByRole('link', { name: 'brochure.pdf' })
      expect(sourceLink).toHaveAttribute('href', '/api/sources/src-1/document')
      expect(screen.queryByRole('link', { name: 'src-1' })).not.toBeInTheDocument()
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('falls back to the source id when source_locator is missing', async () => {
    const bare = { ...listing, source_locator: null }
    mockedApiJson.mockResolvedValueOnce({ listings: [bare] })

    renderBroker(<ListingsPage />)

    await waitFor(() => {
      expect(screen.getByRole('link', { name: 'src-1' })).toHaveAttribute(
        'href',
        '/api/sources/src-1/document',
      )
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('removes a listing after confirm and refreshes the list', async () => {
    mockedApiJson
      .mockResolvedValueOnce({ listings: [listing] })
      .mockResolvedValueOnce({ listing_id: 'lst-1' })
      .mockResolvedValueOnce({ listings: [] })

    renderBroker(<ListingsPage />)

    await waitFor(() => screen.getByText('1 Main St'))
    fireEvent.click(screen.getByRole('button', { name: 'Remove 1 Main St' }))
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings/lst-1', {
        method: 'DELETE',
      })
      expect(screen.queryByRole('link', { name: '1 Main St' })).not.toBeInTheDocument()
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('does not delete when cancel is clicked', async () => {
    mockedApiJson.mockResolvedValueOnce({ listings: [listing] })

    renderBroker(<ListingsPage />)

    await waitFor(() => screen.getByText('1 Main St'))
    fireEvent.click(screen.getByRole('button', { name: 'Remove 1 Main St' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))

    await waitFor(() => {
      expect(screen.getByText('1 Main St')).toBeInTheDocument()
    })
    expect(mockedApiJson).toHaveBeenCalledTimes(1)
    expectNoUiApiCalls(mockedApiJson)
  })
})

describe('ListingDetailPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('shows schema labels when extraction fields are all empty', async () => {
    const bare = {
      id: 'lst-1',
      broker_id: 'brk-1',
      address: 'Victoria PO Box',
      city: 'Victoria',
      price: 100,
      noi: null,
      cap_rate: null,
      size: null,
      as_of: 'April 11, 2025',
      source_id: 'src-vic',
      published: false,
    }
    mockedApiJson.mockResolvedValueOnce(bare).mockResolvedValueOnce({ sent: [] })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings/lst-1')
      expect(screen.getByRole('heading', { name: 'Listing card' })).toBeInTheDocument()
    })
    expect(screen.queryByText('Schema')).not.toBeInTheDocument()
    for (const label of [
      'Name',
      'Deal type',
      'Property type',
      'Type detail',
      'Total price',
      'Lot size',
      'Condition',
      'Region',
      'Postal code',
      'Amenities',
      'Seller',
    ]) {
      const input = screen.getByLabelText(label)
      expect(input).toBeEnabled()
      expect((input as HTMLInputElement).value).toBe('')
    }
    expectNoUiApiCalls(mockedApiJson)
  })

  it('opens a listing and saves card fields via POST /desk/listings/{id}', async () => {
    mockedApiJson
      .mockResolvedValueOnce(listing)
      .mockResolvedValueOnce({ sent: [] })
      .mockResolvedValueOnce({ ...listing, price: 9, region: 'Texas' })
      .mockResolvedValueOnce({ ...listing, price: 9, region: 'Texas' })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings/lst-1')
      expect(screen.getByLabelText('Price')).toBeInTheDocument()
    })
    expect(screen.getByText('Austin')).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Address' })).not.toBeInTheDocument()
    expect(screen.queryByText('Schema')).not.toBeInTheDocument()
    expect(screen.getAllByRole('heading', { name: 'Listing card' })).toHaveLength(1)
    expect(screen.getByLabelText('Property type')).toHaveValue('industrial')
    expect(screen.getByLabelText('Deal type')).toHaveValue('sale')
    expect(screen.getByLabelText('NOI')).toBeInTheDocument()
    expect(screen.getByLabelText('Cap rate')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Price'), { target: { value: '9' } })
    fireEvent.change(screen.getByLabelText('Region'), { target: { value: 'Texas' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save card' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings/lst-1', {
        method: 'POST',
        body: JSON.stringify(fullSaveBody),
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

  it('links the source id on the detail page', async () => {
    mockedApiJson.mockResolvedValueOnce(listing).mockResolvedValueOnce({ sent: [] })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => {
      const sourceLink = screen.getByRole('link', { name: 'brochure.pdf' })
      expect(sourceLink).toHaveAttribute('href', '/api/sources/src-1/document')
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('removes the listing from the detail page after confirm', async () => {
    mockedApiJson
      .mockResolvedValueOnce(listing)
      .mockResolvedValueOnce({ sent: [] })
      .mockResolvedValueOnce({ listing_id: 'lst-1' })
      .mockResolvedValueOnce({ listings: [] })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => screen.getByRole('button', { name: 'Remove listing' }))
    fireEvent.click(screen.getByRole('button', { name: 'Remove listing' }))
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/listings/lst-1', {
        method: 'DELETE',
      })
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('lists the ingest jobs that wrote the listing, newest first', async () => {
    const newer = '2026-03-01T00:00:00+00:00'
    const older = '2026-01-01T00:00:00+00:00'
    const ran = '2026-02-01T00:00:00+00:00'
    mockedApiJson.mockResolvedValueOnce({
      ...listing,
      jobs: [
        {
          id: 'job-new',
          status: 'done',
          created: newer,
          finished: newer,
          initiator: 'ada',
        },
        {
          id: 'job-later',
          status: 'error',
          created: ran,
          finished: ran,
          initiator: 'bea',
        },
        {
          id: 'job-anon',
          status: 'pending',
          created: older,
          finished: null,
          initiator: null,
        },
      ],
    }).mockResolvedValueOnce({ sent: [] })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => {
      expect(screen.getByRole('link', { name: 'job-new' })).toHaveAttribute(
        'href',
        '/desk/jobs/job-new',
      )
    })
    const jobLinks = screen
      .getAllByRole('link')
      .map((link) => link.textContent)
      .filter((text) => text?.startsWith('job-'))
    expect(jobLinks).toEqual(['job-new', 'job-later', 'job-anon'])
    expect(screen.getByRole('link', { name: 'job-later' })).toHaveAttribute(
      'href',
      '/desk/jobs/job-later',
    )
    expect(screen.getByText('done')).toBeInTheDocument()
    expect(screen.getByText('error')).toBeInTheDocument()
    expect(screen.getByText('pending')).toBeInTheDocument()
    expect(screen.getByText(formatJobTime(newer))).toBeInTheDocument()
    expect(screen.getByText(formatJobTime(older))).toBeInTheDocument()
    expect(screen.getByText('ada')).toBeInTheDocument()
    expect(screen.getByText('bea')).toBeInTheDocument()
    expect(screen.getByText('—')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'brochure.pdf' })).toHaveAttribute(
      'href',
      '/api/sources/src-1/document',
    )
    expect(screen.getByRole('button', { name: 'Remove listing' })).toBeInTheDocument()
    expectNoUiApiCalls(mockedApiJson)
  })

  it('links an admin to the admin job page', async () => {
    mockedApiJson
      .mockResolvedValueOnce({
        ...listing,
        jobs: [
          {
            id: 'job-admin',
            status: 'done',
            created: '2026-03-01T00:00:00+00:00',
            finished: '2026-03-01T00:00:00+00:00',
            initiator: 'ada',
          },
        ],
      })
      .mockResolvedValueOnce({ sent: [] })

    renderBroker(<ListingDetailPage />, { ...detailRoute, role: 'Admin' })

    await waitFor(() => {
      expect(screen.getByRole('link', { name: 'job-admin' })).toHaveAttribute(
        'href',
        '/admin/jobs/job-admin',
      )
    })
  })

  it('opens engagement details without investor names', async () => {
    mockedApiJson
      .mockResolvedValueOnce({
        ...listing,
        engagement: [
          { kind: 'save' },
          {
            kind: 'thread',
            activity_at: '2026-03-01T15:00:00+00:00',
            status: 'open',
          },
          {
            kind: 'detail_request',
            title: 'Roof age',
            body: 'Need the roof report',
            investor_id: 'inv-9',
          },
          {
            kind: 'offer',
            property: '1 Main St',
            price: 250000,
            terms: 'cash',
            investor_name: 'Ada',
          },
        ],
      })
      .mockResolvedValueOnce({ sent: [] })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Engagement' })).toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: /Save: Saved/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Thread:/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Detail request:/ })).toBeInTheDocument()
    expect(screen.queryByText('Ada')).not.toBeInTheDocument()
    expect(screen.queryByText('inv-9')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Offer:/ }))

    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('Property')
    expect(dialog).toHaveTextContent('1 Main St')
    expect(dialog).toHaveTextContent('cash')
    expect(dialog).toHaveTextContent('$250,000')
    expect(dialog).not.toHaveTextContent('Ada')
    expect(dialog).not.toHaveTextContent('inv-9')

    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('says when no ingest job matches and keeps the source link', async () => {
    mockedApiJson
      .mockResolvedValueOnce({ ...listing, jobs: [] })
      .mockResolvedValueOnce({ sent: [] })

    renderBroker(<ListingDetailPage />, detailRoute)

    await waitFor(() => {
      expect(screen.getByText('No ingest jobs for this listing.')).toBeInTheDocument()
    })
    expect(screen.getByRole('heading', { name: 'Engagement' })).toBeInTheDocument()
    expect(screen.getByText('No engagement for this listing.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'brochure.pdf' })).toHaveAttribute(
      'href',
      '/api/sources/src-1/document',
    )
    expect(screen.getByRole('button', { name: 'Remove listing' })).toBeInTheDocument()
    expectNoUiApiCalls(mockedApiJson)
  })
})