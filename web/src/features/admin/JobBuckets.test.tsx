/// <reference types="vitest" />

import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiJson } from '@/api/client'
import { JobBuckets } from '@/components/desk/JobBuckets'
import { renderWithProviders } from '@/features/admin/test/render'
import { brokerKeys } from '@/features/broker/queryKeys'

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

const jobs = [
  { id: 'pending-1', kind: 'listing-batch', status: 'pending' },
  { id: 'pending-2', kind: 'listing-batch', status: 'pending' },
  { id: 'failed-1', kind: 'ingest', status: 'error' },
]

function renderBuckets() {
  return renderWithProviders(
    <JobBuckets jobs={jobs} hrefFor={(id) => `/admin/jobs/${id}`} />,
  )
}

describe('JobBuckets', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('drops a job and removes that row', async () => {
    mockedApiJson.mockResolvedValue(undefined)
    const { queryClient } = renderBuckets()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    const user = userEvent.setup()
    const remaining = screen.getByRole('region', { name: 'Remaining' })

    expect(within(remaining).getByText('2')).toBeInTheDocument()
    await user.click(within(remaining).getAllByRole('button', { name: 'Drop' })[0]!)
    expect(mockedApiJson).not.toHaveBeenCalled()
    expect(within(remaining).getByText('Drop this job?')).toBeInTheDocument()

    await user.click(within(remaining).getByRole('button', { name: 'Confirm' }))

    expect(mockedApiJson).toHaveBeenCalledWith('/jobs/pending-1', { method: 'DELETE' })
    await waitFor(() => {
      expect(within(remaining).queryByText('pending-1')).not.toBeInTheDocument()
    })
    expect(within(remaining).getByText('pending-2')).toBeInTheDocument()
    expect(within(remaining).getByText('1')).toBeInTheDocument()
    expect(screen.getByText('failed-1')).toBeInTheDocument()
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['admin', 'jobs'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: brokerKeys.jobs() })
  })

  it('shows a humanized error and keeps the row when drop fails', async () => {
    mockedApiJson.mockRejectedValue(
      new ApiError('not your job', 403, { error: 'not your job' }),
    )
    renderBuckets()
    const user = userEvent.setup()
    const failed = screen.getByRole('region', { name: 'Failed' })

    await user.click(within(failed).getByRole('button', { name: 'Drop' }))
    await user.click(within(failed).getByRole('button', { name: 'Cancel' }))
    expect(mockedApiJson).not.toHaveBeenCalled()
    expect(within(failed).queryByRole('button', { name: 'Confirm' })).not.toBeInTheDocument()

    await user.click(within(failed).getByRole('button', { name: 'Drop' }))
    await user.click(within(failed).getByRole('button', { name: 'Confirm' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'You do not have access to that.',
    )
    expect(within(failed).getByText('failed-1')).toBeInTheDocument()
  })
})
