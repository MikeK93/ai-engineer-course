import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { toast } from 'sonner'

import { ApiError } from '@/api/client'
import {
  CardEditForm,
  type CardFieldValues,
} from '@/components/desk/CardEditForm'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { ListingEditorSkeleton, TableSkeleton } from '@/components/desk/pageSkeletons'
import { PublishToggle } from '@/components/desk/PublishToggle'
import { StatusChip } from '@/components/desk/StatusChip'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { humanizeError } from '@/features/auth/access'
import {
  fetchListing,
  fetchSent,
  publishListing,
  saveListingCard,
  unpublishListing,
} from '@/features/broker/api'
import { parseOptionalNumber } from '@/features/broker/format'
import { brokerKeys } from '@/features/broker/queryKeys'
import type { CardEditBody, DeskListing } from '@/features/broker/types'

const FROZEN = 'This listing is frozen. Unpublish to edit.'

function cardFromListing(listing: DeskListing): CardFieldValues {
  return {
    price: listing.price === null ? '' : String(listing.price),
    noi: listing.noi === null ? '' : String(listing.noi),
    cap_rate: listing.cap_rate === null ? '' : String(listing.cap_rate),
    size: listing.size === null ? '' : String(listing.size),
    as_of: listing.as_of ?? '',
  }
}

function toCardBody(form: CardFieldValues): CardEditBody {
  return {
    price: parseOptionalNumber(form.price),
    noi: parseOptionalNumber(form.noi),
    cap_rate: parseOptionalNumber(form.cap_rate),
    size: parseOptionalNumber(form.size),
    as_of: form.as_of.trim() || null,
  }
}

export function ListingDetailPage() {
  const { listingId = '' } = useParams()
  const queryClient = useQueryClient()
  const listingQuery = useQuery({
    queryKey: brokerKeys.listing(listingId),
    queryFn: () => fetchListing(listingId),
    enabled: Boolean(listingId),
  })
  const sentQuery = useQuery({
    queryKey: brokerKeys.sent(listingId),
    queryFn: () => fetchSent(listingId),
    enabled: Boolean(listingId) && listingQuery.isSuccess,
  })

  const listing = listingQuery.data
  const [form, setForm] = useState<CardFieldValues | null>(null)
  const [saveNote, setSaveNote] = useState<string | null>(null)
  const activeForm = form ?? (listing ? cardFromListing(listing) : null)

  const invalidateListing = async () => {
    await queryClient.invalidateQueries({ queryKey: brokerKeys.listing(listingId) })
    await queryClient.invalidateQueries({ queryKey: brokerKeys.listings() })
  }

  const saveMutation = useMutation({
    mutationFn: (body: CardEditBody) => saveListingCard(listingId, body),
    onSuccess: async (updated) => {
      setForm(cardFromListing(updated))
      setSaveNote(null)
      await invalidateListing()
      toast.success('Card saved')
    },
    onError: (error) => {
      const frozen = error instanceof ApiError && error.status === 409
      const message = frozen ? FROZEN : humanizeError(error)
      setSaveNote(message)
      toast.error(message)
    },
  })

  const publishMutation = useMutation({
    mutationFn: () => publishListing(listingId),
    onSuccess: async (updated) => {
      setForm(cardFromListing(updated))
      await invalidateListing()
      toast.success('Listing published')
    },
    onError: (error) => {
      toast.error(humanizeError(error))
    },
  })

  const unpublishMutation = useMutation({
    mutationFn: () => unpublishListing(listingId),
    onSuccess: async (updated) => {
      setForm(cardFromListing(updated))
      setSaveNote(null)
      await invalidateListing()
      toast.success('Listing unpublished')
    },
    onError: (error) => {
      toast.error(humanizeError(error))
    },
  })

  const frozen = listing?.published === true
  const sentRows = sentQuery.data?.sent ?? []

  return (
    <div className="flex flex-col">
      <Link to="/desk/listings" className="back-link w-fit">
        Back to your listings
      </Link>
      {listingQuery.isLoading ? <ListingEditorSkeleton /> : null}
      {listingQuery.isError ? (
        <ErrorState message={humanizeError(listingQuery.error)} />
      ) : null}
      {listing && activeForm ? (
        <>
          <div className="mb-6 flex flex-wrap items-center gap-3">
            <PageTitle>{listing.address}</PageTitle>
            <StatusChip tone={listing.published ? 'ok' : 'waiting'}>
              {listing.published ? 'Published' : 'Unpublished'}
            </StatusChip>
          </div>
          <p className="-mt-4 mb-6 text-[15px] text-muted-foreground">{listing.city}</p>
          <div className="flex flex-wrap items-start gap-6">
          <div className="flex min-w-0 flex-1 basis-[520px] flex-col gap-5">
          <section className="panel">
            <h2 className="m-0 mb-3.5 text-base font-semibold">Listing card</h2>
            <CardEditForm
              values={activeForm}
              frozen={frozen}
              pending={saveMutation.isPending}
              notice={frozen ? FROZEN : saveNote}
              onChange={(key, value) =>
                setForm({ ...activeForm, [key]: value })
              }
              onSubmit={() => saveMutation.mutate(toCardBody(activeForm))}
            />
            <div className="mt-4 flex flex-wrap gap-2.5 border-t border-border pt-4">
              <PublishToggle
                published={listing.published}
                pending={publishMutation.isPending || unpublishMutation.isPending}
                onPublish={() => publishMutation.mutate()}
                onUnpublish={() => unpublishMutation.mutate()}
              />
            </div>
            <p className="text-[13px] leading-normal text-muted-foreground">
              Publishing puts this listing in the catalog and freezes the card.
            </p>
          </section>
          <section className="panel">
            <h2 className="m-0 mb-3.5 text-base font-semibold">Source</h2>
            <p className="m-0 text-[13px] text-muted-foreground">
              Read only. Source: {listing.source_id}
            </p>
          </section>
          </div>
          <aside className="flex min-w-0 flex-1 basis-[300px] flex-col gap-5">
          <section className="panel">
            <h2 className="m-0 mb-3.5 text-base font-semibold">Sent requests and offers</h2>
            {sentQuery.isLoading ? <TableSkeleton columns={2} rows={3} /> : null}
            {sentQuery.isError ? (
              <ErrorState message={humanizeError(sentQuery.error)} />
            ) : null}
            {!sentQuery.isLoading && sentRows.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No sent rows for this listing.
              </p>
            ) : null}
            {sentRows.length > 0 ? (
              <div className="rounded-xl border border-border bg-card">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Tool</TableHead>
                      <TableHead>Arguments</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {sentRows.map((row, index) => (
                      <TableRow key={`${row.tool}-${index}`}>
                        <TableCell className="font-medium">{row.tool}</TableCell>
                        <TableCell className="font-mono text-xs">
                          {JSON.stringify(row.arguments)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            ) : null}
          </section>
          </aside>
          </div>
        </>
      ) : null}
    </div>
  )
}
