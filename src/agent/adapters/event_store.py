"""SQLite guardrail events. Public API: `SqliteEventStore`, `DEFAULT_EVENT_DB`.

One file. This is not the gateway trace under `evals/runs/gateway`.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from src.agent.domain.guardrail import GuardrailEvent

DEFAULT_EVENT_DB = "output/events.sqlite"
_ROW = "at, kind, listing_id, outcome, question, session_id"


class SqliteEventStore:
    """Append-only events. Each call opens a short connection."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    at TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    listing_id TEXT,
                    outcome TEXT NOT NULL,
                    question TEXT NOT NULL,
                    session_id TEXT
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

    def append(self, event: GuardrailEvent) -> None:
        """Store one event."""
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO events ({_ROW}) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    event.time.isoformat(),
                    event.kind,
                    event.listing_id,
                    event.outcome,
                    event.question,
                    event.session_id,
                ),
            )

    def all(self) -> list[GuardrailEvent]:
        """Events in append order."""
        with self._connect() as conn:
            rows = conn.execute(f"SELECT {_ROW} FROM events ORDER BY id").fetchall()
        return [_event(row) for row in rows]


def _event(row: tuple) -> GuardrailEvent:
    return GuardrailEvent(
        time=datetime.fromisoformat(row[0]),
        kind=row[1],
        listing_id=row[2],
        outcome=row[3],
        question=row[4],
        session_id=row[5],
    )
