"""SQLite watchlist. Public API: `SqliteWatchlistStore`, `DEFAULT_WATCHLIST_DB`.

One file. A pair of investor id and listing id is one row.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from src.agent.domain.watchlist import Watch

DEFAULT_WATCHLIST_DB = "output/watchlist.sqlite"


class SqliteWatchlistStore:
    """Saved listings. Inserting the same pair again leaves one row."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS watchlist (
                    investor_id TEXT NOT NULL,
                    listing_id TEXT NOT NULL,
                    PRIMARY KEY (investor_id, listing_id)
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

    def save(self, investor_id: str, listing_id: str) -> None:
        """Save the pair. A duplicate primary key is ignored."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO watchlist (investor_id, listing_id)
                VALUES (?, ?)
                """,
                (investor_id, listing_id),
            )

    def remove(self, investor_id: str, listing_id: str) -> None:
        """Drop the pair. A missing pair stays missing."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM watchlist WHERE investor_id = ? AND listing_id = ?",
                (investor_id, listing_id),
            )

    def for_investor(self, investor_id: str) -> list[Watch]:
        """That investor's rows, ordered by listing id."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT investor_id, listing_id
                FROM watchlist
                WHERE investor_id = ?
                ORDER BY listing_id
                """,
                (investor_id,),
            ).fetchall()
        return [Watch(investor_id=row[0], listing_id=row[1]) for row in rows]

    def count_saves(self, listing_id: str) -> int:
        """Investors who currently have this listing saved."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM watchlist WHERE listing_id = ?",
                (listing_id,),
            ).fetchone()
        return int(row[0])
