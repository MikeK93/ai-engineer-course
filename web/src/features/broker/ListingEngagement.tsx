import { useState } from 'react'

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { formatJobTime } from '@/features/admin/jobTime'
import { formatPrice } from '@/features/guest/format'
import type { EngagementRecord } from '@/features/broker/types'

const KIND_LABEL: Record<string, string> = {
  save: 'Save',
  thread: 'Thread',
  detail_request: 'Detail request',
  offer: 'Offer',
}

const FIELD_LABEL: Record<string, string> = {
  activity_at: 'When',
  status: 'Status',
  pending_tool: 'Waiting on',
  title: 'Title',
  body: 'Body',
  property: 'Property',
  price: 'Price',
  terms: 'Terms',
}

const FIELD_ORDER = [
  'activity_at',
  'status',
  'pending_tool',
  'title',
  'body',
  'property',
  'price',
  'terms',
]

const HIDDEN = new Set([
  'kind',
  'investor_id',
  'investor_name',
  'investor',
  'owner',
  'owner_id',
  'user_id',
  'username',
  'user_name',
  'email',
  'name',
  'transcript',
  'display_name',
  'session_id',
])

function hiddenKey(key: string): boolean {
  const lowered = key.toLowerCase()
  return HIDDEN.has(lowered) || lowered.includes('investor')
}

function kindLabel(kind: string): string {
  return KIND_LABEL[kind] ?? kind.replace(/_/g, ' ')
}

function toolLabel(tool: string): string {
  if (tool === 'request_more_details') return 'detail request'
  if (tool === 'submit_offer') return 'offer'
  return tool.replace(/_/g, ' ')
}

function statusLabel(status: string): string {
  if (status === 'open') return 'Open'
  if (status === 'waiting') return 'Waiting'
  return status
}

function summary(record: EngagementRecord): string {
  if (record.kind === 'save') return 'Saved'
  if (record.kind === 'thread') {
    const parts: string[] = []
    if (typeof record.activity_at === 'string' && record.activity_at) {
      parts.push(formatJobTime(record.activity_at))
    }
    const status = typeof record.status === 'string' ? record.status : ''
    if (status === 'waiting' && typeof record.pending_tool === 'string') {
      parts.push(`Waiting on ${toolLabel(record.pending_tool)}`)
    } else if (status) {
      parts.push(statusLabel(status))
    }
    return parts.join(' · ') || 'Opened'
  }
  if (record.kind === 'detail_request') {
    if (typeof record.title === 'string' && record.title.trim()) return record.title.trim()
    if (typeof record.body === 'string' && record.body.trim()) return record.body.trim()
    return 'Request sent'
  }
  if (record.kind === 'offer') {
    const parts: string[] = []
    if (typeof record.price === 'number') parts.push(formatPrice(record.price))
    if (typeof record.terms === 'string' && record.terms.trim()) parts.push(record.terms.trim())
    return parts.join(' · ') || 'Offer sent'
  }
  return kindLabel(record.kind)
}

function fieldEntries(record: EngagementRecord): [string, unknown][] {
  const entries = Object.entries(record).filter(
    ([key, value]) => !hiddenKey(key) && value !== null && value !== undefined && value !== '',
  )
  const rank = (key: string) => {
    const index = FIELD_ORDER.indexOf(key)
    return index === -1 ? FIELD_ORDER.length : index
  }
  entries.sort((left, right) => rank(left[0]) - rank(right[0]) || left[0].localeCompare(right[0]))
  return entries
}

function fieldLabel(key: string): string {
  return FIELD_LABEL[key] ?? key.replace(/_/g, ' ')
}

function fieldValue(key: string, value: unknown): string {
  if (key === 'price' && typeof value === 'number') return formatPrice(value)
  if (key === 'activity_at' && typeof value === 'string') return formatJobTime(value)
  if (key === 'status' && typeof value === 'string') return statusLabel(value)
  if (key === 'pending_tool' && typeof value === 'string') return toolLabel(value)
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return JSON.stringify(value)
}

export function ListingEngagement({ records }: { records: EngagementRecord[] }) {
  const [open, setOpen] = useState<EngagementRecord | null>(null)
  const details = open ? fieldEntries(open) : []

  return (
    <section className="panel">
      <h2 className="m-0 mb-3.5 text-base font-semibold">Engagement</h2>
      {records.length === 0 ? (
        <p className="m-0 text-[13px] text-muted-foreground">
          No engagement for this listing.
        </p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {records.map((record, index) => (
            <li key={`${record.kind}-${index}`}>
              <button
                type="button"
                aria-label={`${kindLabel(record.kind)}: ${summary(record)}`}
                className="flex w-full flex-col items-start gap-1 rounded-[10px] border border-border bg-card px-3.5 py-3 text-left transition-colors hover:bg-muted/40"
                onClick={() => setOpen(record)}
              >
                <span className="metric-label">{kindLabel(record.kind)}</span>
                <span className="text-sm text-foreground">{summary(record)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <Dialog
        open={open !== null}
        onOpenChange={(next) => {
          if (!next) setOpen(null)
        }}
      >
        <DialogContent className="sm:max-w-md">
          {open ? (
            <>
              <DialogHeader>
                <DialogTitle>{kindLabel(open.kind)}</DialogTitle>
                <DialogDescription>{summary(open)}</DialogDescription>
              </DialogHeader>
              {details.length === 0 ? (
                <p className="m-0 text-sm text-muted-foreground">
                  No other details are stored for this {kindLabel(open.kind).toLowerCase()}.
                </p>
              ) : (
                <dl className="m-0 grid gap-3">
                  {details.map(([key, value]) => (
                    <div key={key}>
                      <dt className="metric-label">{fieldLabel(key)}</dt>
                      <dd className="mt-1 text-sm whitespace-pre-wrap">{fieldValue(key, value)}</dd>
                    </div>
                  ))}
                </dl>
              )}
            </>
          ) : null}
        </DialogContent>
      </Dialog>
    </section>
  )
}
