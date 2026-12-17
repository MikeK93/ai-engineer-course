"""In-memory `WatchlistStore` for tests."""

from src.agent.domain.watchlist import Watch


class MemoryWatchlistStore:
    """One row per investor and listing. A second save keeps that row."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], Watch] = {}

    def save(self, investor_id: str, listing_id: str) -> None:
        self.rows[(investor_id, listing_id)] = Watch(
            investor_id=investor_id,
            listing_id=listing_id,
        )

    def remove(self, investor_id: str, listing_id: str) -> None:
        self.rows.pop((investor_id, listing_id), None)

    def for_investor(self, investor_id: str) -> list[Watch]:
        return [self.rows[key] for key in sorted(self.rows) if key[0] == investor_id]

    def count_saves(self, listing_id: str) -> int:
        return sum(key[1] == listing_id for key in self.rows)
