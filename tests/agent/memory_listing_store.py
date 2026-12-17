"""In-memory `ListingStore` for tests."""

from src.agent.domain.listing import Listing, Source


class MemoryListingStore:
    """Dict-backed listings and sources. `save_listing` replaces the same id."""

    def __init__(self) -> None:
        self.listings: dict[str, Listing] = {}
        self.sources: dict[str, Source] = {}

    def save_listing(self, listing: Listing) -> None:
        self.listings[listing.id] = listing

    def listing(self, listing_id: str) -> Listing | None:
        return self.listings.get(listing_id)

    def for_broker(self, broker_id: str) -> list[Listing]:
        return sorted(
            (row for row in self.listings.values() if row.broker_id == broker_id),
            key=lambda row: row.id,
        )

    def catalog(self) -> list[Listing]:
        return sorted(
            (row for row in self.listings.values() if row.published),
            key=lambda row: row.id,
        )

    def save_source(self, source: Source) -> None:
        self.sources[source.id] = source

    def source(self, source_id: str) -> Source | None:
        return self.sources.get(source_id)

    def delete_listing(self, listing_id: str) -> None:
        self.listings.pop(listing_id, None)

    def delete_source(self, source_id: str) -> None:
        self.sources.pop(source_id, None)
        self.listings = {
            key: row for key, row in self.listings.items() if row.source_id != source_id
        }

    def sources_for(self, broker_id: str) -> list[Source]:
        return [row for row in self.sources.values() if row.broker_id == broker_id]
