"""SQLite sent rows. Public API: `SqliteSentStore`, `DEFAULT_SENT_DB`.

One file. Not the ticket ledger and not the offer ledger.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from src.agent.domain.sent import Sent

DEFAULT_SENT_DB = "output/sent.sqlite"


class SqliteSentStore:
    """Append-only rows for the owning broker. Each call opens a short connection."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sent (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    listing_id TEXT NOT NULL,
                    tool TEXT NOT NULL,
                    arguments TEXT NOT NULL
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

    def append(self, row: Sent) -> None:
        """Store one finished Allow."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sent (listing_id, tool, arguments) VALUES (?, ?, ?)",
                (row.listing_id, row.tool, json.dumps(row.arguments, sort_keys=True)),
            )

    def for_listing(self, listing_id: str) -> list[Sent]:
        """Rows for this listing, in append order."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT listing_id, tool, arguments FROM sent WHERE listing_id = ? ORDER BY id",
                (listing_id,),
            ).fetchall()
        return [
            Sent(listing_id=listing, tool=tool, arguments=json.loads(payload))
            for listing, tool, payload in rows
        ]
