import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'

import { JobsPage } from '@/features/investor/JobsPage'
import { renderInvestor } from '@/features/investor/testUtils'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return {
    ...actual,
    apiJson: vi.fn(),
  }
})

const mockedApiJson = vi.mocked(apiJson)

describe('JobsPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
    mockedApiJson.mockResolvedValue({ jobs: [] })
  })

  it('POST /jobs/listing-batch and GET /jobs without ingest', async () => {
    mockedApiJson.mockImplementation(async (path, init) => {
      if (path === '/jobs' && !init?.method) {
        return {
          jobs: [{ id: 'job-batch', kind: 'listing-batch' }],
        }
      }
      if (path === '/jobs/listing-batch' && init?.method === 'POST') {
        return { job_id: 'job-batch' }
      }
      return { jobs: [] }
    })

    renderInvestor(<JobsPage />)

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith('/jobs')
    })

    fireEvent.change(screen.getByLabelText(/^questions$/i), {
      target: { value: 'price of A' },
    })
    fireEvent.click(screen.getByRole('button', { name: /start batch/i }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(
        '/jobs/listing-batch',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ questions: ['price of A'] }),
        }),
      )
    })

    expect(screen.getByText('listing-batch')).toBeTruthy()
    expect(screen.queryByText('ingest')).toBeNull()

    for (const [path] of mockedApiJson.mock.calls) {
      expect(String(path)).not.toContain('/ui')
    }
  })

  it('POST /jobs/shortlist-compare', async () => {
    mockedApiJson.mockResolvedValueOnce({ jobs: [] }).mockResolvedValueOnce({
      job_id: 'job-compare',
    })

    renderInvestor(<JobsPage />)
    await waitFor(() => expect(mockedApiJson).toHaveBeenCalled())

    fireEvent.change(screen.getByLabelText(/^property$/i), {
      target: { value: 'Alpha' },
    })
    fireEvent.click(screen.getByRole('button', { name: /start compare/i }))

    await waitFor(() => {
      expect(mockedApiJson).toHaveBeenCalledWith(
        '/jobs/shortlist-compare',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({
            properties: [{ name: 'Alpha', rent: null, area: null }],
          }),
        }),
      )
    })
  })
})