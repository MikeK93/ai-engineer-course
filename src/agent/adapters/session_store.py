"""SQLite session history. Public API: `SessionStore`.

One file. `sessions` holds ids and the caller sha256 that created them.
`messages` holds turns in insert order. API keys are not stored here.
A row with no owner is kept, and no bearer can list, load, or delete it.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class SessionStore:
    """Open one SQLite file and keep conversation turns for each session id."""

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, owner TEXT)"
            )
            columns = {row[1] for row in conn.execute("PRAGMA table_info(sessions)")}
            if "owner" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN owner TEXT")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id)
                )
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create(self, owner: str) -> str:
        """Insert a session owned by this caller sha256 and return its id."""
        session_id = uuid.uuid4().hex
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sessions (id, owner) VALUES (?, ?)",
                (session_id, owner),
            )
        return session_id

    def list_ids(self, owner: str) -> list[str]:
        """Session ids this owner created, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id FROM sessions WHERE owner = ? ORDER BY rowid DESC",
                (owner,),
            ).fetchall()
        return [str(row[0]) for row in rows]

    def delete(self, session_id: str, owner: str) -> bool:
        """Remove the session and its messages when `owner` created it."""
        with self._connect() as conn:
            found = conn.execute(
                "SELECT 1 FROM sessions WHERE id = ? AND owner = ?",
                (session_id, owner),
            ).fetchone()
            if found is None:
                return False
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM sessions WHERE id = ? AND owner = ?", (session_id, owner))
        return True

    def load(self, session_id: str, owner: str | None = None) -> list[tuple[str, str]] | None:
        """Turns in insert order, or None when the id is missing.

        `owner` also hides another bearer's row and a row with no owner.
        """
        with self._connect() as conn:
            if owner is None:
                found = conn.execute(
                    "SELECT 1 FROM sessions WHERE id = ?",
                    (session_id,),
                ).fetchone()
            else:
                found = conn.execute(
                    "SELECT 1 FROM sessions WHERE id = ? AND owner = ?",
                    (session_id, owner),
                ).fetchone()
            if found is None:
                return None
            rows = conn.execute(
                "SELECT role, content FROM messages WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        return [(str(role), str(content)) for role, content in rows]

    def append_exchange(self, session_id: str, question: str, answer: str) -> None:
        """Append one user question and the assistant answer."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (session_id, role, content) VALUES (?, 'user', ?)",
                (session_id, question),
            )
            conn.execute(
                "INSERT INTO messages (session_id, role, content) VALUES (?, 'assistant', ?)",
                (session_id, answer),
            )
