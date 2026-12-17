"""In-memory `SentStore` for tests."""

from src.agent.domain.sent import Sent


class MemorySentStore:
    """List-backed sent rows."""

    def __init__(self) -> None:
        self.rows: list[Sent] = []

    def append(self, row: Sent) -> None:
        self.rows.append(row)

    def for_listing(self, listing_id: str) -> list[Sent]:
        return [row for row in self.rows if row.listing_id == listing_id]
