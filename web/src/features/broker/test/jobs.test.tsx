/// <reference types="vitest" />

import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'
import { formatJobTime } from '@/features/admin/jobTime'
import { JobDetailPage } from '@/features/broker/JobDetailPage'
import { JobsPage } from '@/features/broker/JobsPage'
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
const created = '2026-12-16T21:00:00+00:00'
const finished = '2026-12-16T22:05:00+00:00'

describe('JobsPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('loads ingest jobs from GET /desk/jobs', async () => {
    mockedApiJson.mockResolvedValueOnce({
      jobs: [
        { id: 'ingest-abc', kind: 'ingest', created, finished },
        { id: 'ingest-new', kind: 'ingest', created, finished: null },
      ],
    })

    renderBroker(<JobsPage />, { route: '/desk/jobs' })

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/desk/jobs')
      expect(screen.getByText('ingest-abc')).toBeInTheDocument()
      expect(screen.getAllByText('ingest').length).toBeGreaterThan(0)
    })
    expect(screen.getByRole('columnheader', { name: 'Created at' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Finished at' })).toBeInTheDocument()
    const doneRow = screen.getByRole('row', { name: /ingest-abc/ })
    const doneCells = within(doneRow).getAllByRole('cell')
    expect(doneCells[3]).toHaveTextContent(formatJobTime(created))
    expect(doneCells[4]).toHaveTextContent(formatJobTime(finished))
    const pendingRow = screen.getByRole('row', { name: /ingest-new/ })
    expect(within(pendingRow).getAllByRole('cell')[4].textContent?.trim()).toBe('')
    expectNoUiApiCalls(mockedApiJson)
  })

  it('shows the original document and when an already-stored job ran', async () => {
    mockedApiJson.mockResolvedValue({
      id: 'ingest-abc',
      kind: 'ingest',
      status: 'done',
      processed: 1,
      total: 1,
      created,
      finished,
      result: { already_stored: true },
      source: { kind: 'file', locator: 'copy.pdf', viewable: true },
    })

    renderBroker(<JobDetailPage />, {
      route: '/desk/jobs/ingest-abc',
      routePath: '/desk/jobs/:jobId',
    })

    expect(
      await screen.findByText(
        'This document is already in the corpus. Nothing was added.',
      ),
    ).toBeInTheDocument()
    expect(screen.getByText(formatJobTime(created))).toBeInTheDocument()
    expect(screen.getByText(formatJobTime(finished))).toBeInTheDocument()
    const source = screen.getByRole('link', { name: 'copy.pdf' })
    expect(source).toHaveAttribute('href', '/api/jobs/ingest-abc/source')
    expect(source).toHaveAttribute('target', '_blank')
    expectNoUiApiCalls(mockedApiJson)
  })

  it('links an already-stored document to the listing the broker can publish', async () => {
    mockedApiJson.mockResolvedValue({
      id: 'ingest-abc',
      kind: 'ingest',
      status: 'done',
      processed: 1,
      total: 1,
      created,
      finished,
      result: { already_stored: true, listing_ids: ['lst-1'] },
      source: { kind: 'file', locator: 'copy.pdf', viewable: true },
    })

    renderBroker(<JobDetailPage />, {
      route: '/desk/jobs/ingest-abc',
      routePath: '/desk/jobs/:jobId',
    })

    expect(
      await screen.findByText(
        'This document is already in the corpus. A listing for it is on your desk.',
      ),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open listing' })).toHaveAttribute(
      'href',
      '/desk/listings/lst-1',
    )
    expect(screen.queryByText(/Nothing was added/)).not.toBeInTheDocument()
  })

  it('links an already-stored URL to the original address', async () => {
    mockedApiJson.mockResolvedValue({
      id: 'ingest-link',
      kind: 'ingest',
      status: 'done',
      created,
      finished,
      result: { already_stored: true },
      source: {
        kind: 'link',
        locator: 'https://example.test/pier.html',
        viewable: true,
      },
    })

    renderBroker(<JobDetailPage />, {
      route: '/desk/jobs/ingest-link',
      routePath: '/desk/jobs/:jobId',
    })

    const source = await screen.findByRole('link', {
      name: 'https://example.test/pier.html',
    })
    expect(source).toHaveAttribute('href', 'https://example.test/pier.html')
    expect(source).toHaveAttribute('target', '_blank')
  })

  it('shows that ingestion needs OCR and posts the OCR job', async () => {
    const user = userEvent.setup()
    mockedApiJson.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/jobs/ingest-abc/ocr' && init?.method === 'POST') {
        return { job_id: 'ocr-1', source_id: 'src-1' }
      }
      if (path === '/jobs/ocr-1') {
        return { id: 'ocr-1', kind: 'ocr', status: 'running' }
      }
      if (path === '/jobs/ingest-abc') {
        return {
          id: 'ingest-abc',
          kind: 'ingest',
          status: 'needs_ocr',
          source_id: 'src-1',
          error: null,
        }
      }
      return {}
    })

    renderBroker(<JobDetailPage />, {
      route: '/desk/jobs/ingest-abc',
      routePath: '/desk/jobs/:jobId',
    })

    expect(
      await screen.findByText('Ingestion is incomplete. This document needs OCR.'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Run OCR' }))
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/jobs/ingest-abc/ocr', {
        method: 'POST',
      })
    })
    expectNoUiApiCalls(mockedApiJson)
  })
})