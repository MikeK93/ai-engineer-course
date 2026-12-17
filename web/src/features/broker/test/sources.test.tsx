/// <reference types="vitest" />

import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiJson } from '@/api/client'
import { JobStatus } from '@/components/desk/JobStatus'
import { SourcesPage } from '@/features/broker/SourcesPage'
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

const FILE_SOURCE = {
  id: 'src-1',
  broker_id: 'brk-1',
  kind: 'file' as const,
  locator: 'one.txt',
  body: 'address: 1 Main St',
  submitted_at: '2026-12-15T12:00:00+00:00',
  listing_count: 1,
}

function withAllowance(body: unknown) {
  if (!body || typeof body !== 'object' || !('sources' in body)) return body
  const row = body as {
    sources?: { submitted_at: string }[]
    submissions_used?: number
  }
  if (row.submissions_used != null) return body
  const start = new Date()
  start.setUTCHours(0, 0, 0, 0)
  const used = (row.sources ?? []).filter((item) => new Date(item.submitted_at) >= start).length
  return { ...row, submissions_used: used, submissions_cap: 10, submissions_revoked: false }
}

function mockSources(handlers: {
  list?: () => unknown
  post?: () => unknown
  job?: () => unknown
  remove?: () => unknown
}) {
  mockedApiJson.mockImplementation(async (path, init) => {
    const method = init?.method ?? 'GET'
    if (path === '/sources' && method === 'GET') {
      return withAllowance((handlers.list ?? (() => ({ sources: [] })))())
    }
    if (path === '/sources' && method === 'POST') {
      return (handlers.post ?? (() => ({ job_id: 'job-1', source_id: 'src-2' })))()
    }
    if (String(path).startsWith('/jobs/')) {
      return (
        handlers.job ??
        (() => ({
          id: 'job-1',
          kind: 'ingest',
          status: 'running',
          processed: 0,
          total: 1,
        }))
      )()
    }
    if (method === 'DELETE') {
      return (handlers.remove ?? (() => ({ source_id: 'src-1' })))()
    }
    return { sources: [] }
  })
}

function pdf(name: string, bytes: string, type = 'application/pdf') {
  return new File([bytes], name, { type })
}

function openAddSource() {
  fireEvent.click(screen.getByRole('button', { name: 'Add a source' }))
}

describe('SourcesPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('links file and link source names to the document view', async () => {
    const linkSource = {
      ...FILE_SOURCE,
      id: 'src-link',
      kind: 'link' as const,
      locator: 'https://example.com/offering.pdf',
      listing_count: 0,
    }
    mockSources({ list: () => ({ sources: [FILE_SOURCE, linkSource] }) })
    renderBroker(<SourcesPage />, { route: '/desk/sources' })

    await waitFor(() => {
      const fileLink = screen.getByRole('link', { name: 'one.txt' })
      expect(fileLink).toHaveAttribute('href', '/api/sources/src-1/document')
      expect(fileLink).toHaveAttribute('target', '_blank')
      const urlLink = screen.getByRole('link', {
        name: 'https://example.com/offering.pdf',
      })
      expect(urlLink).toHaveAttribute('href', '/api/sources/src-link/document')
      expect(urlLink).toHaveAttribute('target', '_blank')
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('keeps the form in a dialog and posts one PDF to /sources', async () => {
    mockSources({ list: () => ({ sources: [FILE_SOURCE] }) })
    renderBroker(<SourcesPage />, { route: '/desk/sources' })

    await waitFor(() => {
      expect(screen.getByText('one.txt')).toBeInTheDocument()
    })
    expect(screen.getByRole('columnheader', { name: 'Source' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Type' })).toBeInTheDocument()
    const row = screen.getByRole('row', { name: /one.txt/ })
    expect(row).toHaveTextContent('File')
    expect(row).toHaveTextContent('2026-12-15')
    expect(row).toHaveTextContent('1')
    expect(screen.getByText(/0 of 10 submissions used today/)).toBeInTheDocument()
    expect(screen.queryByLabelText('File')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('One link')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit source' })).not.toBeInTheDocument()

    openAddSource()
    const input = await screen.findByLabelText('File')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(input).toHaveAttribute('accept', '.pdf,application/pdf')
    expect(input).toHaveAttribute('multiple')
    expect(screen.getByLabelText('One link')).toBeInTheDocument()
    expect(screen.getByText('The link is fetched once.')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    await waitFor(() => {
      expect(screen.queryByLabelText('File')).not.toBeInTheDocument()
    })
    expect(screen.getByRole('columnheader', { name: 'Source' })).toBeInTheDocument()

    openAddSource()
    const bytes = '%PDF-1.4'
    fireEvent.change(await screen.findByLabelText('File'), {
      target: { files: [pdf('deck.pdf', bytes)] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Submit source' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sources', {
        method: 'POST',
        body: JSON.stringify({ filename: 'deck.pdf', body: btoa(bytes) }),
      })
    })
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expect(await screen.findByText('job-1')).toBeInTheDocument()
    expect(await screen.findByText('running')).toBeInTheDocument()
    expectNoUiApiCalls(mockedApiJson)
  })

  it('says when the document is already in the corpus and reloads the list', async () => {
    mockSources({
      list: () => ({ sources: [FILE_SOURCE] }),
      job: () => ({
        id: 'job-1',
        kind: 'ingest',
        status: 'done',
        processed: 1,
        total: 1,
        result: { already_stored: true },
      }),
    })
    renderBroker(<SourcesPage />, { route: '/desk/sources' })
    await waitFor(() => {
      expect(screen.getByText('one.txt')).toBeInTheDocument()
    })
    openAddSource()
    fireEvent.change(await screen.findByLabelText('File'), {
      target: { files: [pdf('deck.pdf', '%PDF-1.4')] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Submit source' }))
    expect(
      await screen.findByText(
        'This document is already in the corpus. No listing was extracted from it.',
      ),
    ).toBeInTheDocument()
    await waitFor(() => {
      const lists = mockedApiJson.mock.calls.filter(
        ([path, init]) => path === '/sources' && (init?.method ?? 'GET') === 'GET',
      )
      expect(lists.length).toBeGreaterThan(1)
    })
  })

  it('posts each selected PDF', async () => {
    mockSources({})
    renderBroker(<SourcesPage />, { route: '/desk/sources' })
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sources')
    })
    openAddSource()
    const first = '%PDF-a'
    const second = '%PDF-b'
    fireEvent.change(await screen.findByLabelText('File'), {
      target: { files: [pdf('a.pdf', first), pdf('b.pdf', second)] },
    })
    expect(screen.getByText('a.pdf, b.pdf')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Submit source' }))

    await waitFor(() => {
      const posts = mockedApiJson.mock.calls.filter(([, init]) => init?.method === 'POST')
      expect(posts).toEqual([
        [
          '/sources',
          {
            method: 'POST',
            body: JSON.stringify({ filename: 'a.pdf', body: btoa(first) }),
          },
        ],
        [
          '/sources',
          {
            method: 'POST',
            body: JSON.stringify({ filename: 'b.pdf', body: btoa(second) }),
          },
        ],
      ])
    })
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('keeps submit disabled until every file is accepted, then closes', async () => {
    const pending: Array<(value: unknown) => void> = []
    mockSources({
      post: () =>
        new Promise((resolve) => {
          pending.push(resolve)
        }),
    })
    renderBroker(<SourcesPage />, { route: '/desk/sources' })
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sources')
    })
    openAddSource()
    fireEvent.change(await screen.findByLabelText('File'), {
      target: { files: [pdf('a.pdf', '%PDF-a'), pdf('b.pdf', '%PDF-b')] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Submit source' }))
    expect(screen.getByRole('button', { name: 'Submit source' })).toBeDisabled()

    await waitFor(() => expect(pending).toHaveLength(1))
    expect(screen.getByRole('button', { name: 'Submit source' })).toBeDisabled()
    pending[0]({ job_id: 'job-1', source_id: 'src-a' })

    await waitFor(() => expect(pending).toHaveLength(2))
    expect(screen.getByRole('button', { name: 'Submit source' })).toBeDisabled()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    pending[1]({ job_id: 'job-2', source_id: 'src-b' })

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
  })

  it('keeps the dialog open and enables submit again when a file fails', async () => {
    let rejectPost: ((error: Error) => void) | null = null
    mockSources({
      post: () =>
        new Promise((_resolve, reject) => {
          rejectPost = reject
        }),
    })
    renderBroker(<SourcesPage />, { route: '/desk/sources' })
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sources')
    })
    openAddSource()
    fireEvent.change(await screen.findByLabelText('File'), {
      target: { files: [pdf('a.pdf', '%PDF-a')] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Submit source' }))
    expect(screen.getByRole('button', { name: 'Submit source' })).toBeDisabled()
    await waitFor(() => expect(rejectPost).not.toBeNull())
    rejectPost?.(new Error('Failed to fetch'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Failed to fetch')
    expect(screen.getByRole('button', { name: 'Submit source' })).toBeEnabled()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('posts a pasted link and rejects a file together with that link', async () => {
    mockSources({})
    renderBroker(<SourcesPage />, { route: '/desk/sources' })

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sources')
    })

    openAddSource()
    fireEvent.change(await screen.findByLabelText('One link'), {
      target: { value: 'https://example.com/offering' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Submit source' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sources', {
        method: 'POST',
        body: JSON.stringify({ url: 'https://example.com/offering' }),
      })
    })
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })

    openAddSource()
    fireEvent.change(await screen.findByLabelText('One link'), {
      target: { value: 'https://example.com/offering' },
    })
    fireEvent.change(screen.getByLabelText('File'), {
      target: { files: [pdf('deck.pdf', '%PDF-1.4')] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Submit source' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Send either a file or a link.',
    )
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(
      mockedApiJson.mock.calls.filter(([, init]) => init?.method === 'POST'),
    ).toHaveLength(1)
    expectNoUiApiCalls(mockedApiJson)
  })

  it('rejects a non-pdf before posting', async () => {
    mockSources({})
    renderBroker(<SourcesPage />, { route: '/desk/sources' })
    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sources')
    })

    openAddSource()
    const input = await screen.findByLabelText('File')
    fireEvent.change(input, {
      target: { files: [new File(['<p>'], 'page.html', { type: 'text/html' })] },
    })
    expect(await screen.findByRole('alert')).toHaveTextContent('PDF')
    fireEvent.change(screen.getByLabelText('File'), {
      target: { files: [pdf('om.pdf', '%PDF', 'text/plain')] },
    })
    expect(screen.getByRole('alert')).toHaveTextContent('PDF')
    fireEvent.click(screen.getByRole('button', { name: 'Submit source' }))
    expect(
      mockedApiJson.mock.calls.some(([, init]) => init?.method === 'POST'),
    ).toBe(false)
  })

  it('counts submissions since UTC midnight', async () => {
    mockSources({
      list: () => ({
        sources: [
          FILE_SOURCE,
          {
            ...FILE_SOURCE,
            id: 'src-today',
            locator: 'today.txt',
            submitted_at: new Date().toISOString(),
          },
        ],
      }),
    })
    renderBroker(<SourcesPage />, { route: '/desk/sources' })
    expect(
      await screen.findByText('1 of 10 submissions used today. Resets at 00:00 UTC.'),
    ).toBeInTheDocument()
  })

  it('deletes a source via DELETE /sources/{id}', async () => {
    mockSources({
      list: () => ({
        sources: [
          {
            id: 'src-del',
            broker_id: 'brk-1',
            kind: 'link',
            locator: 'https://example.com/deck',
            body: '',
            submitted_at: '2026-12-15T12:00:00+00:00',
            listing_count: 0,
          },
        ],
      }),
      remove: () => ({ source_id: 'src-del' }),
    })
    renderBroker(<SourcesPage />, { route: '/desk/sources' })

    await waitFor(() => screen.getByText('https://example.com/deck'))
    expect(screen.getByText('Link')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete' }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/sources/src-del', {
        method: 'DELETE',
      })
    })
    expectNoUiApiCalls(mockedApiJson)
  })

  it('shows a list failure without the empty state', async () => {
    mockedApiJson.mockRejectedValue(new ApiError('broker required', 403))
    renderBroker(<SourcesPage />, { route: '/desk/sources' })
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'You do not have access',
    )
    expect(screen.queryByText('No sources submitted yet.')).not.toBeInTheDocument()
  })

  it('links the confirmed listing and names a place the text did not state', async () => {
    mockedApiJson.mockResolvedValue({
      id: 'job-1',
      kind: 'ingest',
      status: 'done',
      result: {
        already_stored: true,
        listing_ids: ['lst-9'],
        missing: ['address', 'city'],
      },
    })
    renderBroker(<JobStatus jobId="job-1" />)
    expect(await screen.findByRole('link', { name: 'Open listing' })).toHaveAttribute(
      'href',
      '/desk/listings/lst-9',
    )
    expect(
      screen.getByText('address and city are not in this document.'),
    ).toBeInTheDocument()
    expect(screen.queryByText(/No listing was extracted/)).not.toBeInTheDocument()
  })

  it('sends an admin to the admin job list', async () => {
    mockSources({})
    renderBroker(<SourcesPage />, { route: '/desk/sources', role: 'Admin' })
    const link = await screen.findByRole('link', { name: 'Ingest jobs' })
    expect(link).toHaveAttribute('href', '/admin/jobs')
  })
})
