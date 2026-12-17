"""SQLite listings. Public API: `SqliteListingStore`, `DEFAULT_LISTING_DB`.

One file, separate from the ticket ledger. Each call opens a short connection.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from src.agent.domain.listing import Listing, Source

DEFAULT_LISTING_DB = "output/listings.sqlite"
_LISTING = "id, broker_id, address, city, price, noi, cap_rate, size, as_of, source_id, published"
_SOURCE = "id, broker_id, kind, locator, body, submitted_at"


class SqliteListingStore:
    """Published rows are the catalog. A broker's list includes unpublished rows."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS listings (
                    id TEXT PRIMARY KEY,
                    broker_id TEXT NOT NULL,
                    address TEXT NOT NULL,
                    city TEXT NOT NULL,
                    price REAL,
                    noi REAL,
                    cap_rate REAL,
                    size REAL,
                    as_of TEXT,
                    source_id TEXT NOT NULL,
                    published INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sources (
                    id TEXT PRIMARY KEY,
                    broker_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    locator TEXT NOT NULL,
                    body TEXT NOT NULL,
                    submitted_at TEXT NOT NULL
                )
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def save_listing(self, listing: Listing) -> None:
        """Insert or replace one listing."""
        with self._connect() as conn:
            conn.execute(
                f"INSERT OR REPLACE INTO listings ({_LISTING}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    listing.id,
                    listing.broker_id,
                    listing.address,
                    listing.city,
                    listing.price,
                    listing.noi,
                    listing.cap_rate,
                    listing.size,
                    listing.as_of,
                    listing.source_id,
                    int(listing.published),
                ),
            )

    def listing(self, listing_id: str) -> Listing | None:
        """The listing with this id, or None."""
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {_LISTING} FROM listings WHERE id = ?",
                (listing_id,),
            ).fetchone()
        return _listing(row)

    def for_broker(self, broker_id: str) -> list[Listing]:
        """Every listing this broker owns, published or not."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_LISTING} FROM listings WHERE broker_id = ? ORDER BY id",
                (broker_id,),
            ).fetchall()
        return [_listing(row) for row in rows]

    def catalog(self) -> list[Listing]:
        """Published listings."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_LISTING} FROM listings WHERE published = 1 ORDER BY id"
            ).fetchall()
        return [_listing(row) for row in rows]

    def save_source(self, source: Source) -> None:
        """Insert or replace one source document."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sources
                    (id, broker_id, kind, locator, body, submitted_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    source.id,
                    source.broker_id,
                    source.kind,
                    source.locator,
                    source.body,
                    source.submitted_at.isoformat(),
                ),
            )

    def source(self, source_id: str) -> Source | None:
        """The source with this id, or None."""
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {_SOURCE} FROM sources WHERE id = ?",
                (source_id,),
            ).fetchone()
        return _source(row)

    def sources_for(self, broker_id: str) -> list[Source]:
        """Sources this broker submitted."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_SOURCE} FROM sources WHERE broker_id = ?",
                (broker_id,),
            ).fetchall()
        return [_source(row) for row in rows]

    def delete_source(self, source_id: str) -> None:
        """Delete the source and the listings drawn from it."""
        with self._connect() as conn:
            conn.execute("DELETE FROM listings WHERE source_id = ?", (source_id,))
            conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))


def _source(row: tuple | None) -> Source | None:
    if row is None:
        return None
    return Source(
        id=row[0],
        broker_id=row[1],
        kind=row[2],
        locator=row[3],
        body=row[4],
        submitted_at=datetime.fromisoformat(row[5]),
    )


def _listing(row: tuple | None) -> Listing | None:
    if row is None:
        return None
    return Listing(
        id=row[0],
        broker_id=row[1],
        address=row[2],
        city=row[3],
        price=row[4],
        noi=row[5],
        cap_rate=row[6],
        size=row[7],
        as_of=row[8],
        source_id=row[9],
        published=bool(row[10]),
    )
