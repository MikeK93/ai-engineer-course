import { screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiJson } from '@/api/client'
import { DashboardPage } from '@/features/admin/pages/DashboardPage'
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

const SNAPSHOT = {
  latency: {
    e2e_ms_avg: 120,
    e2e_ms_p50: 80.4,
    e2e_ms_p99: 400.2,
    ttft_ms_avg: 30,
    ttft_ms_p50: 22,
    ttft_ms_p99: 90,
  },
  traffic: { requests: 12, dont_know: 3, dont_know_share: 0.25 },
  errors: { rate_limit: 1, guard_block: 2, provider: 0 },
  saturation: {
    queue_depth: 4,
    rate_limit: 60,
    budget_cap_usd: 10,
    budget_used_usd: 8.5,
    budget_used_fraction: 0.85,
  },
  jobs: {
    pending: 2,
    running: 1,
    needs_confirm: 0,
    needs_ocr: 0,
    done: 9,
    error: 7,
    duration_ms_p50: 1500.4,
  },
}

describe('DashboardPage', () => {
  beforeEach(() => {
    mockedApiJson.mockReset()
  })

  it('shows gateway signals and job totals from GET /metrics', async () => {
    mockedApiJson.mockResolvedValueOnce(SNAPSHOT)
    renderWithProviders(<DashboardPage />)

    expect(await screen.findByText('80 ms')).toBeInTheDocument()
    expect(screen.getByText('400 ms')).toBeInTheDocument()
    expect(screen.getByText('25%')).toBeInTheDocument()
    expect(screen.getByText('4')).toBeInTheDocument()
    expect(screen.getByText('$8.50')).toBeInTheDocument()
    expect(screen.getByText('Near cap')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Jobs' })).toBeInTheDocument()
    expect(screen.getByText('9')).toBeInTheDocument()
    expect(screen.getByText('7')).toBeInTheDocument()
    expect(screen.getByText('1500 ms')).toBeInTheDocument()
    expect(mockedApiJson).toHaveBeenCalledWith('/metrics')
  })
})
