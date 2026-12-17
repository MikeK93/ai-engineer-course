import { Link, useParams } from 'react-router-dom'

import { ApiError } from '@/api/client'
import { useAppSelector } from '@/app/hooks'
import { ErrorState } from '@/components/desk/ErrorState'
import { ListingCard } from '@/components/desk/ListingCard'
import { ListingCardSkeleton } from '@/components/desk/pageSkeletons'
import { Button, buttonVariants } from '@/components/ui/button'
import { humanizeError, normalizeRole } from '@/features/auth/access'
import { usePublishedListing } from '@/features/guest/queries'
import { useRemoveWatch, useSaveWatch, useWatchlist } from '@/features/investor/queries'
import { cn } from '@/lib/utils'

export function ListingCardPage() {
  const { listingId = '' } = useParams<{ listingId: string }>()
  const role = useAppSelector((state) => state.auth.role)
  const investor = normalizeRole(role) === 'investor'
  const { data, isPending, isError, error } = usePublishedListing(listingId)
  const watch = useWatchlist(investor)
  const save = useSaveWatch()
  const remove = useRemoveWatch()

  if (!listingId) {
    return <ErrorState message="This listing is not in the catalog." />
  }

  if (isPending) {
    return <ListingCardSkeleton />
  }

  if (isError || !data) {
    const missing = error instanceof ApiError && error.status === 404
    return (
      <div className="flex flex-col gap-4">
        <ErrorState
          message={
            missing
              ? 'This listing is not in the catalog.'
              : humanizeError(error)
          }
        />
        <Link to="/search" className="back-link w-fit">
          Back to search
        </Link>
      </div>
    )
  }

  return (
    <div className="flex flex-col">
      <Link to="/search" className="back-link w-fit">
        Back to search
      </Link>
      <div className="flex flex-wrap items-start gap-6">
        <div className="min-w-0 flex-[2] basis-[560px]">
          <ListingCard listing={data} />
        </div>
        <div className="flex min-w-0 flex-1 basis-[280px] flex-col gap-5">
          {investor ? (
            <section className="panel">
              <h2 className="m-0 mb-3.5 text-base font-semibold">Actions</h2>
              <div className="flex flex-col gap-3">
                <Button
                  type="button"
                  variant={watch.data?.listing_ids.includes(data.id) ? 'destructive' : 'outline'}
                  className="w-full"
                  disabled={save.isPending || remove.isPending}
                  onClick={() => {
                    if (watch.data?.listing_ids.includes(data.id)) {
                      remove.mutate(data.id)
                      return
                    }
                    save.mutate({ listing_id: data.id })
                  }}
                >
                  {save.isPending
                    ? 'Saving…'
                    : remove.isPending
                      ? 'Removing…'
                      : watch.data?.listing_ids.includes(data.id)
                        ? 'Remove from watchlist'
                        : 'Save to watchlist'}
                </Button>
                <span className="text-[13px] text-muted-foreground">
                  {watch.data?.listing_ids.includes(data.id)
                    ? 'This listing is on your watchlist.'
                    : 'Saving it again keeps one row on your watchlist.'}
                </span>
                <Link
                  to={`/listings/${encodeURIComponent(data.id)}/thread`}
                  className={cn(buttonVariants(), 'w-full')}
                >
                  Open thread
                </Link>
                <span className="text-[13px] text-muted-foreground">
                  Chat about this listing. Requests and offers are confirmed here.
                </span>
                {save.isError || remove.isError ? (
                  <p className="text-sm" role="alert">
                    {humanizeError(save.error ?? remove.error)}
                  </p>
                ) : null}
              </div>
            </section>
          ) : (
            <section className="panel">
              <p className="m-0 text-[13px] leading-normal text-muted-foreground">
                Guests see this card without Save or Open thread.
              </p>
            </section>
          )}
        </div>
      </div>
    </div>
  )
}
