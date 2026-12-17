import { PencilIcon, Trash2Icon } from 'lucide-react'
import { useState } from 'react'

import { ErrorState } from '@/components/desk/ErrorState'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { humanizeError } from '@/features/auth/access'
import {
  formatSessionRowTime,
  groupSessions,
  labelForSession,
  listingHintForSession,
  listingIdForRow,
} from '@/features/investor/sessionThreads'
import { Input } from '@/components/ui/input'
import type { InvestorSession } from '@/features/investor/types'
import { cn } from '@/lib/utils'

type SessionsThreadListProps = {
  rows: InvestorSession[]
  activeSessionId?: string
  activeListingId?: string
  starting: boolean
  pending: boolean
  error: unknown
  onStart: () => void
  onSelect: (row: InvestorSession) => void
  onRemove: (row: InvestorSession) => void | Promise<void>
  onRename: (row: InvestorSession, name: string) => void | Promise<void>
}

export function SessionsThreadList({
  rows,
  activeSessionId,
  activeListingId,
  starting,
  pending,
  error,
  onStart,
  onSelect,
  onRemove,
  onRename,
}: SessionsThreadListProps) {
  const groups = groupSessions(rows)
  const [pendingRemove, setPendingRemove] = useState<InvestorSession | null>(null)
  const [removing, setRemoving] = useState(false)
  const [pendingRename, setPendingRename] = useState<InvestorSession | null>(null)
  const [renameDraft, setRenameDraft] = useState('')
  const [renaming, setRenaming] = useState(false)

  const pendingLabel = pendingRemove ? labelForSession(pendingRemove) : ''

  return (
    <>
      <nav aria-label="Threads" className="flex min-h-0 flex-1 flex-col gap-2">
        {pending ? <TableSkeleton columns={1} rows={3} /> : null}
        {error ? <ErrorState message={humanizeError(error)} /> : null}
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pr-0.5 md:max-h-none">
          {!pending && rows.length === 0 ? (
            <p className="m-0 px-2 py-1 text-xs leading-normal text-muted-foreground">
              No threads yet. Open a listing thread from Search, or start one below.
            </p>
          ) : null}
          {groups.map((group) => (
            <section key={group.key} className="mb-3 last:mb-0">
              <h2 className="mb-1 px-2 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                {group.label}
              </h2>
              <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
                {group.rows.map((row) => {
                  const listingId = listingIdForRow(row)
                  const selected =
                    (activeSessionId != null && row.session_id === activeSessionId) ||
                    (listingId != null && listingId === activeListingId)
                  const label = labelForSession(row)
                  const listingHint = listingHintForSession(row)
                  const time = formatSessionRowTime(row.activity_at)
                  return (
                    <li key={row.session_id}>
                      <div
                        className={cn(
                          'group flex items-center gap-0.5 rounded-md',
                          selected ? 'bg-sidebar-accent' : 'hover:bg-sidebar-accent/60',
                        )}
                      >
                        <button
                          type="button"
                          className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5 text-left text-sm"
                          onClick={() => onSelect(row)}
                        >
                          <span
                            className={cn(
                              'size-1.5 shrink-0 rounded-full',
                              row.waiting ? 'bg-amber-500' : 'bg-transparent',
                            )}
                            aria-hidden={!row.waiting}
                            title={row.waiting ? 'Waiting on confirm' : undefined}
                          />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate font-medium text-foreground">
                              {label}
                            </span>
                            {listingHint ? (
                              <span className="block truncate text-[11px] text-muted-foreground">
                                {listingHint}
                              </span>
                            ) : null}
                          </span>
                          {time ? (
                            <time
                              className="shrink-0 text-[11px] tabular-nums text-muted-foreground"
                              dateTime={row.activity_at}
                            >
                              {time}
                            </time>
                          ) : null}
                        </button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          className="shrink-0 max-lg:opacity-100 lg:opacity-0 lg:group-hover:opacity-100 lg:focus:opacity-100"
                          aria-label={`Rename ${label}`}
                          onClick={(event) => {
                            event.stopPropagation()
                            setPendingRename(row)
                            setRenameDraft(label)
                          }}
                        >
                          <PencilIcon className="size-3.5" />
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          className="mr-0.5 shrink-0 max-lg:opacity-100 lg:opacity-0 lg:group-hover:opacity-100 lg:focus:opacity-100"
                          aria-label={`Delete ${label}`}
                          onClick={(event) => {
                            event.stopPropagation()
                            setPendingRemove(row)
                          }}
                        >
                          <Trash2Icon className="size-3.5" />
                        </Button>
                      </div>
                    </li>
                  )
                })}
              </ul>
            </section>
          ))}
        </div>
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="mt-1 w-full shrink-0"
          disabled={starting}
          onClick={onStart}
        >
          {starting ? 'Starting…' : 'Start a session'}
        </Button>
      </nav>

      <Dialog
        open={pendingRemove != null}
        onOpenChange={(open) => {
          if (!open && !removing) setPendingRemove(null)
        }}
      >
        <DialogContent showCloseButton={false} className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Delete this thread?</DialogTitle>
            <DialogDescription>
              {pendingLabel
                ? `“${pendingLabel}” will be removed from your list. This cannot be undone.`
                : 'This thread will be removed from your list.'}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2 sm:gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={removing}
              onClick={() => setPendingRemove(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={removing || !pendingRemove}
              onClick={() => {
                if (!pendingRemove) return
                setRemoving(true)
                void Promise.resolve(onRemove(pendingRemove))
                  .then(() => setPendingRemove(null))
                  .finally(() => setRemoving(false))
              }}
            >
              {removing ? 'Deleting…' : 'Delete'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={pendingRename != null}
        onOpenChange={(open) => {
          if (!open && !renaming) {
            setPendingRename(null)
            setRenameDraft('')
          }
        }}
      >
        <DialogContent showCloseButton={false} className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Rename thread</DialogTitle>
            <DialogDescription>
              This name appears in your thread list and stays after you reload.
            </DialogDescription>
          </DialogHeader>
          <Input
            value={renameDraft}
            onChange={(event) => setRenameDraft(event.target.value)}
            aria-label="Thread name"
            autoFocus
            onKeyDown={(event) => {
              if (event.key !== 'Enter' || renaming || !pendingRename) return
              const name = renameDraft.trim()
              if (!name) return
              setRenaming(true)
              void Promise.resolve(onRename(pendingRename, name))
                .then(() => {
                  setPendingRename(null)
                  setRenameDraft('')
                })
                .finally(() => setRenaming(false))
            }}
          />
          <DialogFooter className="gap-2 sm:gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={renaming}
              onClick={() => {
                setPendingRename(null)
                setRenameDraft('')
              }}
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={renaming || !pendingRename || !renameDraft.trim()}
              onClick={() => {
                if (!pendingRename) return
                const name = renameDraft.trim()
                if (!name) return
                setRenaming(true)
                void Promise.resolve(onRename(pendingRename, name))
                  .then(() => {
                    setPendingRename(null)
                    setRenameDraft('')
                  })
                  .finally(() => setRenaming(false))
              }}
            >
              {renaming ? 'Saving…' : 'Save'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}