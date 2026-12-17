import { useState, type ReactNode } from 'react'

import { Button } from '@/components/ui/button'

const PAGE_SIZE = 8

function clampPage(page: number, total: number): number {
  const last = Math.max(0, Math.ceil(total / PAGE_SIZE) - 1)
  if (page < 0) return 0
  return page > last ? last : page
}

export type JobsTablePage = {
  total: number
  start: number
  end: number
  rows: <T>(items: T[]) => T[]
  onPrev: () => void
  onNext: () => void
  prevDisabled: boolean
  nextDisabled: boolean
}

export function useJobsTablePage(total: number): JobsTablePage {
  const [page, setPage] = useState(0)
  const safe = clampPage(page, total)
  if (safe !== page) setPage(safe)
  const startIndex = safe * PAGE_SIZE
  const last = Math.max(0, Math.ceil(total / PAGE_SIZE) - 1)
  return {
    total,
    start: total === 0 ? 0 : startIndex + 1,
    end: Math.min(total, startIndex + PAGE_SIZE),
    rows: (items) => items.slice(startIndex, startIndex + PAGE_SIZE),
    onPrev: () => setPage(safe - 1),
    onNext: () => setPage(safe + 1),
    prevDisabled: safe === 0,
    nextDisabled: safe >= last,
  }
}

export function JobsTableFrame({
  page,
  children,
}: {
  page: JobsTablePage
  children: ReactNode
}) {
  return (
    <>
      <div className="jobs-table-scroll">{children}</div>
      <nav
        aria-label="Job pages"
        className="mt-3 flex w-full min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-2"
      >
        <p className="m-0 text-sm text-muted-foreground tabular-nums">
          {page.start}–{page.end} of {page.total}
        </p>
        <div className="flex gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={page.onPrev}
            disabled={page.prevDisabled}
          >
            Previous
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={page.onNext}
            disabled={page.nextDisabled}
          >
            Next
          </Button>
        </div>
      </nav>
    </>
  )
}
