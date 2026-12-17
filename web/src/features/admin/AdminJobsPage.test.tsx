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
      expect(screen.getByRole('link', { name: batchId })).toBeInTheDocument()
    })
    expect(screen.getByRole('columnheader', { name: 'Created on' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Finished on' })).toBeInTheDocument()
    expect(screen.getByText('listing-batch')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: ingestId })).toHaveAttribute(
      'href',
      `/admin/jobs/${ingestId}`,
    )
    expect(screen.getByText('ingest')).toBeInTheDocument()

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

    expect(mockedApiJson).toHaveBeenCalledWith('/admin/jobs')
    for (const call of mockedApiJson.mock.calls) {
      expect(String(call[0])).not.toMatch(/^\/ui/)
      expect(String(call[0])).not.toMatch(/^\/jobs\//)
    }
  })

  it('opens the job and shows its error, result, and arguments', async () => {
    mockJobs()
    const user = userEvent.setup()
    renderJobs()

    await user.click(await screen.findByRole('link', { name: ingestId }))

    expect(await screen.findByText('missing source')).toBeInTheDocument()
    expect(screen.getByText('cap rate is 6%')).toBeInTheDocument()
    expect(screen.getByText('submit_offer')).toBeInTheDocument()
    expect(screen.getByText('12')).toBeInTheDocument()
    expect(screen.getByText(formatJobTime(finished))).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to jobs' })).toHaveAttribute(
      'href',
      '/admin/jobs',
    )
    expect(document.body.textContent).not.toContain(secretQuestion)
    expect(document.body.textContent).not.toContain(uploadBody)
    expect(mockedApiJson).toHaveBeenCalledWith(`/admin/jobs/${ingestId}`)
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
