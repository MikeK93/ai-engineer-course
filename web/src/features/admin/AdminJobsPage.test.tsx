import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Route, Routes } from 'react-router-dom'

import { ApiError, apiJson } from '@/api/client'
import { formatJobTime } from '@/features/admin/jobTime'
import { AdminJobDetailPage } from '@/features/admin/pages/AdminJobDetailPage'
import { AdminJobsPage } from '@/features/admin/pages/AdminJobsPage'
import { renderWithProviders } from '@/features/admin/test/render'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
    apiFetch: vi.fn(),
  }
})

const mockedApiJson = vi.mocked(apiJson)

const batchId = 'job-batch-1'
const ingestId = 'job-ingest-1'
const created = '2026-12-16T21:00:00+00:00'
const finished = '2026-12-16T22:05:00+00:00'
const secretQuestion = 'secret-question-text'
const uploadBody = 'raw-upload-body'

function mockJobs() {
  mockedApiJson.mockImplementation(async (path: string) => {
    if (path === '/admin/jobs') {
      return {
        jobs: [
          {
            id: batchId,
            kind: 'listing-batch',
            status: 'pending',
            created,
            finished: null,
            questions: [secretQuestion],
            upload: uploadBody,
          },
          {
            id: ingestId,
            kind: 'ingest',
            status: 'error',
            created,
            finished,
          },
        ],
      }
    }
    if (path === `/admin/jobs/${ingestId}`) {
      return {
        id: ingestId,
        kind: 'ingest',
        status: 'error',
        created,
        finished,
        error: 'missing source',
        result: [{ answer: 'cap rate is 6%' }],
        pending_tool: { name: 'submit_offer', args: { price: 12 } },
        events: [{ at: finished, status: 'error' }],
        questions: [secretQuestion],
        upload: uploadBody,
      }
    }
    throw new Error(String(path))
  })
}

function renderJobs(path = '/admin/jobs') {
  return renderWithProviders(
    <Routes>
      <Route path="/admin/jobs" element={<AdminJobsPage />} />
      <Route path="/admin/jobs/:jobId" element={<AdminJobDetailPage />} />
    </Routes>,
    { router: { initialEntries: [path] } },
  )
}

describe('AdminJobsPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('GET /admin/jobs and lists investor and ingest job ids and kinds', async () => {
    mockJobs()
    renderJobs()

    await waitFor(() => {
      expect(screen.getAllByRole('link', { name: batchId }).length).toBeGreaterThan(0)
    })
    expect(screen.getByRole('columnheader', { name: 'Created on' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Finished on' })).toBeInTheDocument()
    expect(screen.getAllByText('listing-batch').length).toBeGreaterThan(0)
    for (const link of screen.getAllByRole('link', { name: ingestId })) {
      expect(link).toHaveAttribute('href', `/admin/jobs/${ingestId}`)
    }
    expect(screen.getAllByText('ingest').length).toBeGreaterThan(0)

    const remaining = screen.getByRole('region', { name: 'Remaining' })
    expect(within(remaining).getByRole('link', { name: batchId })).toBeInTheDocument()
    expect(within(remaining).getByText('1')).toBeInTheDocument()
    const failed = screen.getByRole('region', { name: 'Failed' })
    expect(within(failed).getByRole('link', { name: ingestId })).toBeInTheDocument()
    expect(within(failed).getByText('error')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'In progress' })).toHaveTextContent(
      'None in progress.',
    )

    const pendingRow = screen.getByRole('row', { name: new RegExp(batchId) })
    const pendingCells = within(pendingRow).getAllByRole('cell')
    expect(pendingCells[3]).toHaveTextContent(formatJobTime(created))
    expect(pendingCells[4].textContent?.trim()).toBe('')

    const errorRow = screen.getByRole('row', { name: new RegExp(ingestId) })
    expect(within(errorRow).getAllByRole('cell')[4]).toHaveTextContent(
      formatJobTime(finished),
    )

    expect(document.body.textContent).not.toContain(secretQuestion)
    expect(document.body.textContent).not.toContain(uploadBody)

    expect(screen.getByText('1–2 of 2')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
    expect(screen.getByRole('table').closest('.jobs-table-scroll')).toBeTruthy()

    expect(mockedApiJson).toHaveBeenCalledWith('/admin/jobs')
    for (const call of mockedApiJson.mock.calls) {
      expect(String(call[0])).not.toMatch(/^\/ui/)
      expect(String(call[0])).not.toMatch(/^\/jobs\//)
    }
  })

  it('pages eight jobs at a time and clamps when a page disappears', async () => {
    const user = userEvent.setup()
    const created = '2026-12-16T21:00:00+00:00'
    let rows = Array.from({ length: 9 }, (_, index) => ({
      id: `job-${index + 1}`,
      kind: 'ingest',
      status: 'done',
      created,
      finished: created,
    }))
    mockedApiJson.mockImplementation(async (path: string) => {
      if (path === '/admin/jobs') return { jobs: rows }
      throw new Error(String(path))
    })
    const { queryClient } = renderWithProviders(<AdminJobsPage />)

    expect(await screen.findByRole('link', { name: 'job-1' })).toHaveAttribute(
      'href',
      '/admin/jobs/job-1',
    )
    expect(screen.queryByRole('link', { name: 'job-9' })).not.toBeInTheDocument()
    expect(screen.getByText('1–8 of 9')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next' })).toBeEnabled()

    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByRole('link', { name: 'job-9' })).toHaveAttribute(
      'href',
      '/admin/jobs/job-9',
    )
    expect(screen.queryByRole('link', { name: 'job-1' })).not.toBeInTheDocument()
    expect(screen.getByText('9–9 of 9')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()

    rows = rows.slice(0, 8)
    await queryClient.invalidateQueries({ queryKey: ['admin', 'jobs'] })
    await waitFor(() => {
      expect(screen.getByText('1–8 of 8')).toBeInTheDocument()
    })
    expect(screen.getByRole('link', { name: 'job-1' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'job-9' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
  })

  it('opens the job and shows its error, result, and arguments', async () => {
    mockJobs()
    const user = userEvent.setup()
    renderJobs()

    const failed = await screen.findByRole('region', { name: 'Failed' })
    await user.click(within(failed).getByRole('link', { name: ingestId }))

    expect(await screen.findByText('missing source')).toBeInTheDocument()
    expect(screen.getByText('cap rate is 6%')).toBeInTheDocument()
    expect(screen.getByText('submit_offer')).toBeInTheDocument()
    expect(screen.getByText('12')).toBeInTheDocument()
    expect(screen.getByText('Trace')).toBeInTheDocument()
    expect(screen.getAllByText(formatJobTime(finished))).toHaveLength(2)
    expect(screen.getByRole('link', { name: 'Back to jobs' })).toHaveAttribute(
      'href',
      '/admin/jobs',
    )
    expect(document.body.textContent).not.toContain(secretQuestion)
    expect(document.body.textContent).not.toContain(uploadBody)
    expect(mockedApiJson).toHaveBeenCalledWith(`/admin/jobs/${ingestId}`)
  })

  it('retries a failed job', async () => {
    const user = userEvent.setup()
    mockedApiJson.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === `/jobs/${ingestId}/retry` && init?.method === 'POST') {
        return { id: ingestId, status: 'pending' }
      }
      if (path === `/admin/jobs/${ingestId}`) {
        return {
          id: ingestId,
          kind: 'ingest',
          status: 'error',
          created,
          finished,
          error: 'missing source',
          result: null,
          pending_tool: null,
        }
      }
      throw new Error(String(path))
    })
    renderJobs(`/admin/jobs/${ingestId}`)

    await user.click(await screen.findByRole('button', { name: 'Retry' }))
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(`/jobs/${ingestId}/retry`, {
        method: 'POST',
      })
    })
  })

  it('links an ingest job to the file it stored', async () => {
    mockedApiJson.mockResolvedValue({
      id: ingestId,
      kind: 'ingest',
      status: 'done',
      created,
      finished,
      error: null,
      result: null,
      pending_tool: null,
      source: {
        id: 'src-brochure',
        kind: 'file',
        locator: 'brochure.pdf',
        viewable: true,
      },
    })
    renderJobs(`/admin/jobs/${ingestId}`)

    const source = await screen.findByRole('link', { name: 'brochure.pdf' })
    expect(source).toHaveAttribute('href', `/api/admin/jobs/${ingestId}/source`)
    expect(source).toHaveAttribute('target', '_blank')
  })

  it('leaves finished blank on the detail page for a pending job', async () => {
    mockedApiJson.mockResolvedValue({
      id: batchId,
      kind: 'listing-batch',
      status: 'pending',
      created,
      finished: null,
      error: null,
      result: null,
      pending_tool: null,
    })
    renderJobs(`/admin/jobs/${batchId}`)

    expect(await screen.findByText(batchId)).toBeInTheDocument()
    const finished = screen.getByText('Finished').closest('div')
    expect(finished?.querySelector('dd')?.textContent?.trim()).toBe('')
    expect(screen.queryByText('Trace')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    expect(screen.queryByText('missing source')).not.toBeInTheDocument()
  })

  it('fills status from the job read when the list omits it', async () => {
    mockedApiJson.mockImplementation(async (path: string) => {
      if (path === '/admin/jobs') {
        return { jobs: [{ id: batchId, kind: 'listing-batch' }] }
      }
      if (path === `/jobs/${batchId}`) {
        return { id: batchId, kind: 'listing-batch', status: 'done' }
      }
      throw new Error(String(path))
    })
    renderWithProviders(<AdminJobsPage />)
    expect(await screen.findByText('done')).toBeInTheDocument()
    expect(mockedApiJson).toHaveBeenCalledWith(`/jobs/${batchId}`)
  })

  it('shows a table skeleton while the list loads', () => {
    mockedApiJson.mockReturnValue(new Promise(() => {}))
    renderWithProviders(<AdminJobsPage />)
    expect(screen.getByText('Loading')).toBeInTheDocument()
  })

  it('shows an already-stored ingest as a listing outcome', async () => {
    mockedApiJson.mockResolvedValue({
      id: ingestId,
      kind: 'ingest',
      status: 'done',
      created,
      finished,
      error: null,
      result: { already_stored: true, listing_ids: [] },
      pending_tool: null,
      source: {
        id: 'src-om',
        kind: 'file',
        locator: 'memorandum.pdf',
        viewable: true,
      },
    })
    renderJobs(`/admin/jobs/${ingestId}`)

    expect(
      await screen.findByText(
        'This document is already in the corpus. No listing was extracted from it.',
      ),
    ).toBeInTheDocument()
    expect(screen.queryByText(/listing_ids/)).not.toBeInTheDocument()
    expect(screen.queryByText(/already_stored/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('links an already-stored ingest to the listing this account can open', async () => {
    mockedApiJson.mockResolvedValue({
      id: ingestId,
      kind: 'ingest',
      status: 'done',
      created,
      finished,
      error: null,
      result: { already_stored: true, listing_ids: ['lst-1'] },
      pending_tool: null,
    })
    renderJobs(`/admin/jobs/${ingestId}`)

    expect(await screen.findByRole('link', { name: 'Open listing' })).toHaveAttribute(
      'href',
      '/desk/listings/lst-1',
    )
  })

  it('says when an already-stored listing belongs to another account', async () => {
    mockedApiJson.mockResolvedValue({
      id: ingestId,
      kind: 'ingest',
      status: 'done',
      created,
      finished,
      error: null,
      result: { already_stored: true, listing_ids: [], held_by_other: true },
      pending_tool: null,
    })
    renderJobs(`/admin/jobs/${ingestId}`)

    expect(
      await screen.findByText(
        'This document is already in the corpus. A listing for it belongs to another account.',
      ),
    ).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Open listing' })).not.toBeInTheDocument()
  })

  it('retries a finished ingest job', async () => {
    const user = userEvent.setup()
    mockedApiJson.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === `/jobs/${ingestId}/retry` && init?.method === 'POST') {
        return { id: ingestId, status: 'pending' }
      }
      if (path === `/admin/jobs/${ingestId}`) {
        return {
          id: ingestId,
          kind: 'ingest',
          status: 'done',
          created,
          finished,
          error: null,
          result: null,
          pending_tool: null,
          events: [{ at: finished, status: 'done' }],
        }
      }
      throw new Error(String(path))
    })
    renderJobs(`/admin/jobs/${ingestId}`)

    await user.click(await screen.findByRole('button', { name: 'Retry' }))
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(`/jobs/${ingestId}/retry`, {
        method: 'POST',
      })
    })
  })

  it('shows a copyable trace id on the job detail page', async () => {
    const traceId = 'abc123def456'
    mockedApiJson.mockResolvedValue({
      id: ingestId,
      kind: 'ingest',
      status: 'done',
      created,
      finished,
      error: null,
      result: null,
      pending_tool: null,
      trace_id: traceId,
      events: [{ at: finished, status: 'running', trace_id: traceId }],
    })
    renderJobs(`/admin/jobs/${ingestId}`)

    expect(await screen.findByText('Trace ID')).toBeInTheDocument()
    const ids = screen.getAllByText(traceId)
    expect(ids.length).toBeGreaterThanOrEqual(1)
    expect(ids[0]).toHaveClass('select-all')
  })

  it('uses the error treatment when the job is missing', async () => {
    mockedApiJson.mockRejectedValue(
      new ApiError('not found', 404, { error: 'not found' }),
    )
    renderJobs('/admin/jobs/missing-job')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This job is not available.',
    )
    expect(screen.getByRole('link', { name: 'Back to jobs' })).toBeInTheDocument()
  })
})
