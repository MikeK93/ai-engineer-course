import { useParams } from 'react-router-dom'

import { ErrorState } from '@/components/desk/ErrorState'
import { SessionsPage } from '@/features/investor/SessionsPage'

export function ListingThreadPage() {
  const { listingId = '' } = useParams<{ listingId: string }>()
  if (!listingId) {
    return <ErrorState message="This listing is not in the catalog." />
  }
  return <SessionsPage focusListingId={listingId} />
}