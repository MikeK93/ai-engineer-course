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
    expect(screen.getByRole('region', { name: 'In progress' })).toHaveTextContent(
      'None in progress.',
    )
    expect(screen.getByText('1–2 of 2')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
    expect(screen.getByRole('table').closest('.jobs-table-scroll')).toBeTruthy()
    expectNoUiApiCalls(mockedApiJson)
  })

  it('pages eight ingest jobs and keeps the job link', async () => {
    const user = userEvent.setup()
    const rows = Array.from({ length: 9 }, (_, index) => ({
      id: `ingest-${index + 1}`,
      kind: 'ingest',
      created,
      finished,
    }))
    mockedApiJson.mockImplementation(async (path: string) => {
      if (path === '/desk/jobs') return { jobs: rows }
      const id = path.split('/').pop()
      return { id, kind: 'ingest', status: 'done' }
    })

    renderBroker(<JobsPage />, { route: '/desk/jobs' })

    expect(await screen.findByRole('link', { name: 'ingest-1' })).toHaveAttribute(
      'href',
      '/desk/jobs/ingest-1',
    )
    expect(screen.queryByRole('link', { name: 'ingest-9' })).not.toBeInTheDocument()
    expect(screen.getByText('1–8 of 9')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()

    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByRole('link', { name: 'ingest-9' })).toHaveAttribute(
      'href',
      '/desk/jobs/ingest-9',
    )
    expect(screen.queryByRole('link', { name: 'ingest-1' })).not.toBeInTheDocument()
    expect(screen.getByText('9–9 of 9')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()

    await user.click(screen.getByRole('button', { name: 'Previous' }))
    expect(screen.getByRole('link', { name: 'ingest-1' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'ingest-9' })).not.toBeInTheDocument()
    expectNoUiApiCalls(mockedApiJson)
  })

  it('puts running, queued, and failed ingest jobs on cards', async () => {
    mockedApiJson.mockImplementation(async (path: string) => {
      if (path === '/desk/jobs') {
        return {
          jobs: [
            { id: 'run-1', kind: 'ingest', created, finished: null },
            { id: 'ocr-1', kind: 'ingest', created, finished: null },
            { id: 'ask-1', kind: 'ingest', created, finished: null },
            { id: 'wait-1', kind: 'ingest', created, finished: null },
            { id: 'bad-1', kind: 'ingest', created, finished },
            { id: 'ok-1', kind: 'ingest', created, finished },
          ],
        }
      }
      const status: Record<string, string> = {
        '/jobs/run-1': 'running',
        '/jobs/ocr-1': 'needs_ocr',
        '/jobs/ask-1': 'needs_confirm',
        '/jobs/wait-1': 'pending',
        '/jobs/bad-1': 'error',
        '/jobs/ok-1': 'done',
      }
      const id = path.split('/').pop()
      return { id, kind: 'ingest', status: status[path] }
    })

    renderBroker(<JobsPage />, { route: '/desk/jobs' })

    const progress = await screen.findByRole('region', { name: 'In progress' })
    expect(within(progress).getByRole('link', { name: 'run-1' })).toHaveAttribute(
      'href',
      '/desk/jobs/run-1',
    )
    expect(within(progress).getByRole('link', { name: 'ocr-1' })).toBeInTheDocument()
    expect(within(progress).getByRole('link', { name: 'ask-1' })).toBeInTheDocument()
    expect(within(progress).getByText('3')).toBeInTheDocument()
    expect(progress).not.toHaveTextContent('ok-1')

    const remaining = screen.getByRole('region', { name: 'Remaining' })
    expect(within(remaining).getByRole('link', { name: 'wait-1' })).toHaveAttribute(
      'href',
      '/desk/jobs/wait-1',
    )
    expect(within(remaining).getByText('pending')).toBeInTheDocument()

    const failed = screen.getByRole('region', { name: 'Failed' })
    expect(within(failed).getByRole('link', { name: 'bad-1' })).toBeInTheDocument()
    expect(within(failed).getByText('error')).toBeInTheDocument()
    expect(failed).not.toHaveTextContent('ok-1')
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
        'This document is already in the corpus. No listing was extracted from it.',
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
    expect(screen.queryByText(/No listing was extracted/)).not.toBeInTheDocument()
  })

  it('says when an already-stored document belongs to another account', async () => {
    mockedApiJson.mockResolvedValue({
      id: 'ingest-abc',
      kind: 'ingest',
      status: 'done',
      created,
      finished,
      result: { already_stored: true, listing_ids: [], held_by_other: true },
      source: { kind: 'file', locator: 'copy.pdf', viewable: true },
    })

    renderBroker(<JobDetailPage />, {
      route: '/desk/jobs/ingest-abc',
      routePath: '/desk/jobs/:jobId',
    })

    expect(
      await screen.findByText(
        'This document is already in the corpus. A listing for it belongs to another account.',
      ),
    ).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Open listing' })).not.toBeInTheDocument()
    expect(screen.queryByText(/listing_ids/)).not.toBeInTheDocument()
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

  it('retries a failed ingest', async () => {
    const user = userEvent.setup()
    mockedApiJson.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/jobs/ingest-abc/retry' && init?.method === 'POST') {
        return {
          id: 'ingest-abc',
          kind: 'ingest',
          status: 'pending',
          error: null,
        }
      }
      if (path === '/jobs/ingest-abc') {
        return {
          id: 'ingest-abc',
          kind: 'ingest',
          status: 'error',
          error: 'index down',
        }
      }
      return {}
    })

    renderBroker(<JobDetailPage />, {
      route: '/desk/jobs/ingest-abc',
      routePath: '/desk/jobs/:jobId',
    })

    expect(await screen.findByText('index down')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/jobs/ingest-abc/retry', {
        method: 'POST',
      })
    })
    expect(await screen.findByText('pending')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    expectNoUiApiCalls(mockedApiJson)
  })

  it('retries a finished ingest so the same source can be extracted again', async () => {
    const user = userEvent.setup()
    mockedApiJson.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/jobs/ingest-abc/retry' && init?.method === 'POST') {
        return {
          id: 'ingest-abc',
          kind: 'ingest',
          status: 'pending',
          error: null,
          result: null,
        }
      }
      if (path === '/jobs/ingest-abc') {
        return {
          id: 'ingest-abc',
          kind: 'ingest',
          status: 'done',
          source: { id: 'src-1', kind: 'file', locator: 'gs10_document.pdf', viewable: true },
          result: {
            already_stored: true,
            listing_ids: ['lst-1'],
            missing: ['address', 'city'],
          },
        }
      }
      return {}
    })

    renderBroker(<JobDetailPage />, {
      route: '/desk/jobs/ingest-abc',
      routePath: '/desk/jobs/:jobId',
    })

    expect(await screen.findByText('gs10_document.pdf')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/jobs/ingest-abc/retry', {
        method: 'POST',
      })
    })
    expect(await screen.findByText('pending')).toBeInTheDocument()
    expectNoUiApiCalls(mockedApiJson)
  })
})