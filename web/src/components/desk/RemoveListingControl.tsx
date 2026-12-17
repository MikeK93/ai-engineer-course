import { Trash2Icon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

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
import { deleteListing } from '@/features/broker/api'

type Props = {
  listingId: string
  label: string
  variant?: 'icon' | 'button'
  onRemoved: () => void | Promise<void>
}

export function RemoveListingControl({
  listingId,
  label,
  variant = 'icon',
  onRemoved,
}: Props) {
  const [open, setOpen] = useState(false)
  const [removing, setRemoving] = useState(false)

  const confirmRemove = async () => {
    setRemoving(true)
    try {
      await deleteListing(listingId)
      await onRemoved()
      setOpen(false)
      toast.success('Listing removed')
    } catch (error) {
      toast.error(humanizeError(error))
    } finally {
      setRemoving(false)
    }
  }

  return (
    <>
      {variant === 'icon' ? (
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label={`Remove ${label}`}
          onClick={() => setOpen(true)}
        >
          <Trash2Icon className="size-3.5" />
        </Button>
      ) : (
        <Button type="button" variant="destructive" size="sm" onClick={() => setOpen(true)}>
          Remove listing
        </Button>
      )}
      <Dialog
        open={open}
        onOpenChange={(next) => {
          if (!next && !removing) setOpen(false)
        }}
      >
        <DialogContent showCloseButton={false} className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Remove this listing?</DialogTitle>
            <DialogDescription>
              {label
                ? `“${label}” will be removed from your desk. The source document and any other listings from that source stay.`
                : 'This listing will be removed from your desk. The source document stays.'}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2 sm:gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={removing}
              onClick={() => setOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={removing}
              onClick={() => void confirmRemove()}
            >
              {removing ? 'Removing…' : 'Remove'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}