import type { ReactNode } from 'react'

import { Skeleton } from '@/components/ui/skeleton'

function Busy({ children }: { children: ReactNode }) {
  return (
    <div aria-busy="true">
      <span className="sr-only">Loading</span>
      {children}
    </div>
  )
}

export function TableSkeleton({
  columns,
  rows = 5,
}: {
  columns: number
  rows?: number
}) {
  return (
    <Busy>
      <div className="skeleton-table">
        <div
          className="skeleton-table-head"
          style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
        >
          {Array.from({ length: columns }, (_, index) => (
            <Skeleton key={index} className="h-3 w-16" />
          ))}
        </div>
        {Array.from({ length: rows }, (_, row) => (
          <div
            key={row}
            className="skeleton-table-row"
            style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
          >
            {Array.from({ length: columns }, (_, column) => (
              <Skeleton
                key={column}
                className={column === 0 ? 'h-4 w-40 max-w-full' : 'h-4 w-14 max-w-full'}
              />
            ))}
          </div>
        ))}
      </div>
    </Busy>
  )
}

export function CatalogSkeleton({ count = 3 }: { count?: number }) {
  return (
    <Busy>
      <div className="grid w-full grid-cols-[repeat(auto-fill,minmax(340px,1fr))] gap-4 text-left">
        {Array.from({ length: count }, (_, index) => (
          <div
            key={index}
            className="flex flex-col gap-3.5 rounded-[10px] border border-border bg-card p-5"
          >
            <div className="flex items-baseline justify-between gap-3">
              <Skeleton className="h-5 w-2/3" />
              <Skeleton className="h-3 w-16" />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Skeleton card className="h-12" />
              <Skeleton card className="h-12" />
              <Skeleton className="h-8" />
              <Skeleton className="h-8" />
            </div>
            <div className="flex items-center justify-between border-t border-border pt-3">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="h-4 w-20" />
            </div>
          </div>
        ))}
      </div>
    </Busy>
  )
}

export function ListingCardSkeleton() {
  return (
    <Busy>
      <div className="flex flex-col">
        <Skeleton className="mb-2 h-4 w-28" />
        <div className="flex flex-wrap items-start gap-6">
          <div className="panel min-w-0 flex-[2] basis-[560px]">
            <Skeleton className="h-6 w-24" />
            <Skeleton className="mt-3 h-8 w-2/3" />
            <Skeleton className="mt-2 h-4 w-32" />
            <div className="mt-6 grid grid-cols-3 gap-x-5 gap-y-6">
              {Array.from({ length: 6 }, (_, index) => (
                <div key={index} className="flex flex-col gap-2">
                  <Skeleton className="h-3 w-14" />
                  <Skeleton className="h-7 w-24" />
                </div>
              ))}
            </div>
            <Skeleton className="mt-6 h-4 w-full" />
          </div>
          <div className="panel flex min-w-0 flex-1 basis-[280px] flex-col gap-3">
            <Skeleton className="h-5 w-20" />
            <Skeleton card className="h-11 w-full" />
            <Skeleton className="h-3 w-full" />
            <Skeleton card className="h-11 w-full" />
          </div>
        </div>
      </div>
    </Busy>
  )
}

export function ListingEditorSkeleton() {
  return (
    <Busy>
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-6 w-24" />
      </div>
      <Skeleton className="mb-6 h-4 w-32" />
      <div className="flex flex-wrap items-start gap-6">
        <div className="panel flex min-w-0 flex-1 basis-[520px] flex-col gap-3">
          <Skeleton className="h-5 w-28" />
          <div className="grid grid-cols-2 gap-3">
            {Array.from({ length: 4 }, (_, index) => (
              <Skeleton key={index} className="h-11" />
            ))}
          </div>
          <Skeleton className="h-11 w-full" />
          <div className="mt-1 flex gap-2.5">
            <Skeleton card className="h-11 w-28" />
            <Skeleton card className="h-11 w-28" />
          </div>
        </div>
        <div className="panel flex min-w-0 flex-1 basis-[300px] flex-col gap-3">
          <Skeleton className="h-5 w-44" />
          <TableSkeleton columns={2} rows={3} />
        </div>
      </div>
    </Busy>
  )
}

export function TranscriptSkeleton() {
  return (
    <Busy>
      <div className="flex flex-col gap-4">
        <Skeleton card className="h-16 w-[72%] self-end" />
        <Skeleton card className="h-24 w-[78%]" />
        <Skeleton card className="h-14 w-[64%] self-end" />
        <Skeleton card className="h-16 w-[70%]" />
      </div>
    </Busy>
  )
}

export function ListingSideSkeleton() {
  return (
    <aside aria-busy="true" className="flex min-w-0 flex-1 basis-[280px] flex-col gap-5">
      <section className="panel">
        <Skeleton className="h-5 w-28" />
        <div className="mt-4 grid grid-cols-2 gap-4">
          {Array.from({ length: 4 }, (_, index) => (
            <div key={index} className="flex flex-col gap-2">
              <Skeleton className="h-3 w-14" />
              <Skeleton className="h-5 w-16" />
            </div>
          ))}
        </div>
        <Skeleton className="mt-4 h-4 w-32" />
      </section>
    </aside>
  )
}

export function JobStatusSkeleton() {
  return (
    <Busy>
      <div className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
        <div className="flex items-center gap-2">
          <Skeleton className="h-4 w-24" />
          <Skeleton className="h-6 w-16" />
        </div>
        <Skeleton className="h-4 w-32" />
      </div>
    </Busy>
  )
}

export function PageSkeleton() {
  return (
    <Busy>
      <Skeleton className="h-8 w-48" />
      <Skeleton className="mt-2 h-4 w-80 max-w-full" />
      <div className="mt-6">
        <TableSkeleton columns={4} rows={4} />
      </div>
    </Busy>
  )
}
