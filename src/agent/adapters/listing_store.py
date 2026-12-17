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
_SCHEMA_COLUMNS = {
    "name": "TEXT",
    "deal_type": "TEXT",
    "property_type": "TEXT",
    "type_other": "TEXT",
    "total_price": "REAL",
    "size_sqft": "REAL",
    "condition": "TEXT",
    "region": "TEXT",
    "postal_code": "TEXT",
    "amenities": "TEXT",
    "seller": "TEXT",
}
_COLUMNS = (
    "id",
    "broker_id",
    "address",
    "city",
    "price",
    "noi",
    "cap_rate",
    "size",
    "as_of",
    "source_id",
    "published",
    *_SCHEMA_COLUMNS,
)
_LISTING = ", ".join(_COLUMNS)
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
            _ensure_schema_columns(conn)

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
                f"INSERT OR REPLACE INTO listings ({_LISTING}) VALUES ({', '.join('?' for _ in _COLUMNS)})",
                _values(listing),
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

    def delete_listing(self, listing_id: str) -> None:
        """Delete one listing. The source document stays."""
        with self._connect() as conn:
            conn.execute("DELETE FROM listings WHERE id = ?", (listing_id,))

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


def _ensure_schema_columns(conn: sqlite3.Connection) -> None:
    have = {row[1] for row in conn.execute("PRAGMA table_info(listings)")}
    for name, kind in _SCHEMA_COLUMNS.items():
        if name not in have:
            conn.execute(f"ALTER TABLE listings ADD COLUMN {name} {kind}")


def _values(listing: Listing) -> tuple:
    values = []
    for name in _COLUMNS:
        value = getattr(listing, name)
        if name == "published":
            value = int(value)
        values.append(value)
    return tuple(values)


def _listing(row: tuple | None) -> Listing | None:
    if row is None:
        return None
    data = dict(zip(_COLUMNS, row, strict=True))
    data["published"] = bool(data["published"])
    return Listing(**data)
