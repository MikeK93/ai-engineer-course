"""SQLite session history. Public API: `SessionStore`.

One file. `sessions` holds ids and the caller sha256 that created them.
`messages` holds turns in insert order. API keys are not stored here.
A row with no owner is kept, and no bearer can list, load, or delete it.
A Redis session slot does not copy this file. Another process sees the rows
only when it opens the same path.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from src.agent.domain.session_title import session_title_from_question


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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
            if "listing_id" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN listing_id TEXT")
            if "pending_tool" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN pending_tool TEXT")
            if "pending_args" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN pending_args TEXT")
            if "kind" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN kind TEXT")
            if "activity_at" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN activity_at TEXT")
            if "display_name" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN display_name TEXT")
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS sessions_one_listing
                ON sessions(owner, listing_id) WHERE listing_id IS NOT NULL
                """
            )
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS sessions_one_ask
                ON sessions(owner) WHERE kind = 'ask'
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    unverified INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (session_id) REFERENCES sessions(id)
                )
                """
            )
            message_columns = {row[1] for row in conn.execute("PRAGMA table_info(messages)")}
            if "unverified" not in message_columns:
                conn.execute(
                    "ALTER TABLE messages ADD COLUMN unverified INTEGER NOT NULL DEFAULT 0"
                )
            if "created_at" not in message_columns:
                conn.execute("ALTER TABLE messages ADD COLUMN created_at TEXT")
            if "tools" not in message_columns:
                conn.execute("ALTER TABLE messages ADD COLUMN tools TEXT")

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

    @contextmanager
    def _immediate(self) -> Iterator[sqlite3.Connection]:
        """One write transaction. The lock is taken before the read."""
        conn = sqlite3.connect(self.path, isolation_level=None)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def create(self, owner: str) -> str:
        """Insert a session owned by this caller sha256 and return its id."""
        session_id = uuid.uuid4().hex
        touched = _now_iso()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sessions (id, owner, activity_at) VALUES (?, ?, ?)",
                (session_id, owner, touched),
            )
        return session_id

    def open_ask(self, owner: str) -> str:
        """The session for this owner that is not tied to a listing.

        One id per owner. A second open returns the same id.
        """
        found = self.ask_session(owner)
        if found is not None:
            return found
        session_id = uuid.uuid4().hex
        touched = _now_iso()
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO sessions (id, owner, kind, activity_at) VALUES (?, ?, 'ask', ?)",
                    (session_id, owner, touched),
                )
        except sqlite3.IntegrityError:
            found = self.ask_session(owner)
            if found is None:
                raise
            return found
        return session_id

    def ask_session(self, owner: str) -> str | None:
        """Ask session id for this owner, or None when they have not opened one."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM sessions WHERE owner = ? AND kind = 'ask'",
                (owner,),
            ).fetchone()
        if row is None:
            return None
        return str(row[0])

    def open_listing(self, owner: str, listing_id: str) -> str:
        """The session for this owner and listing, created on the first open.

        `owner` is the caller key hash. Two listings are two ids.
        """
        found = self._listing_session(owner, listing_id)
        if found is not None:
            return found
        session_id = uuid.uuid4().hex
        touched = _now_iso()
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO sessions (id, owner, listing_id, activity_at) VALUES (?, ?, ?, ?)",
                    (session_id, owner, listing_id, touched),
                )
        except sqlite3.IntegrityError:
            found = self._listing_session(owner, listing_id)
            if found is None:
                raise
            return found
        return session_id

    def listing_for(self, session_id: str, owner: str) -> str | None:
        """Listing on this owned session, or None when it is not a listing thread."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT listing_id FROM sessions WHERE id = ? AND owner = ?",
                (session_id, owner),
            ).fetchone()
        if row is None or row[0] is None:
            return None
        return str(row[0])

    def keep_card(self, session_id: str, owner: str, tool: str, args: dict) -> bool:
        """Store the first waiting card. A card that is already waiting stays."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT pending_tool FROM sessions WHERE id = ? AND owner = ?",
                (session_id, owner),
            ).fetchone()
            if row is None or row[0]:
                return False
            conn.execute(
                """
                UPDATE sessions SET pending_tool = ?, pending_args = ?
                WHERE id = ? AND owner = ?
                """,
                (tool, json.dumps(args, sort_keys=True), session_id, owner),
            )
        return True

    def card(self, session_id: str, owner: str) -> tuple[str, dict] | None:
        """Waiting tool name and arguments, or None."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT pending_tool, pending_args FROM sessions WHERE id = ? AND owner = ?",
                (session_id, owner),
            ).fetchone()
        if row is None or not row[0]:
            return None
        return str(row[0]), json.loads(row[1] or "{}")

    def clear_card(self, session_id: str, owner: str) -> None:
        """Drop a waiting card. Leaving the page does not call this."""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions SET pending_tool = NULL, pending_args = NULL
                WHERE id = ? AND owner = ?
                """,
                (session_id, owner),
            )

    def claim_card(self, session_id: str, owner: str) -> tuple[str, dict] | None:
        """Take the waiting card and commit before the tool runs. The loser gets nothing."""
        with self._immediate() as conn:
            row = conn.execute(
                "SELECT pending_tool, pending_args FROM sessions WHERE id = ? AND owner = ?",
                (session_id, owner),
            ).fetchone()
            if row is None or not row[0]:
                return None
            conn.execute(
                """
                UPDATE sessions SET pending_tool = NULL, pending_args = NULL
                WHERE id = ? AND owner = ?
                """,
                (session_id, owner),
            )
            return str(row[0]), json.loads(row[1] or "{}")

    def restore_card(self, session_id: str, owner: str, tool: str, args: dict) -> bool:
        """Put a claimed card back. A card that is already waiting stays."""
        with self._immediate() as conn:
            row = conn.execute(
                "SELECT pending_tool FROM sessions WHERE id = ? AND owner = ?",
                (session_id, owner),
            ).fetchone()
            if row is None or row[0]:
                return False
            conn.execute(
                """
                UPDATE sessions SET pending_tool = ?, pending_args = ?
                WHERE id = ? AND owner = ?
                """,
                (tool, json.dumps(args, sort_keys=True), session_id, owner),
            )
        return True

    def list_owned(
        self, owner: str
    ) -> list[tuple[str, str | None, str | None, str | None, str | None]]:
        """Session id, listing id, waiting tool, activity_at, display_name; newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, listing_id, pending_tool, activity_at, display_name FROM sessions
                WHERE owner = ? ORDER BY COALESCE(activity_at, '') DESC, rowid DESC
                """,
                (owner,),
            ).fetchall()
        return [
            (
                str(row[0]),
                None if row[1] is None else str(row[1]),
                None if row[2] is None else str(row[2]),
                None if row[3] is None else str(row[3]),
                None if row[4] is None else str(row[4]),
            )
            for row in rows
        ]

    def resolved_name(self, session_id: str, display_name: str | None) -> str:
        if display_name is not None and display_name.strip():
            return display_name.strip()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT content FROM messages
                WHERE session_id = ? AND role = 'user'
                ORDER BY id LIMIT 1
                """,
                (session_id,),
            ).fetchone()
        return session_title_from_question(None if row is None else str(row[0]))

    def rename(self, session_id: str, owner: str, name: str) -> bool:
        title = name.strip()
        if not title:
            return False
        with self._connect() as conn:
            updated = conn.execute(
                """
                UPDATE sessions SET display_name = ?
                WHERE id = ? AND owner = ?
                """,
                (title, session_id, owner),
            )
            return updated.rowcount > 0

    def _touch(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET activity_at = ? WHERE id = ?",
                (_now_iso(), session_id),
            )

    def count_for_listing(self, listing_id: str) -> int:
        """Threads opened on this listing. The transcript stays in the message table."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM sessions WHERE listing_id = ?",
                (listing_id,),
            ).fetchone()
        return int(row[0])

    def threads_for(self, listing_id: str) -> list[tuple[str | None, str | None]]:
        """Activity time and waiting tool for each thread on this listing.

        Owner, display name, and messages stay in the table.
        """
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT activity_at, pending_tool FROM sessions
                WHERE listing_id = ?
                ORDER BY COALESCE(activity_at, ''), rowid
                """,
                (listing_id,),
            ).fetchall()
        return [
            (
                None if row[0] is None else str(row[0]),
                None if row[1] is None else str(row[1]),
            )
            for row in rows
        ]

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
            if not self._visible(conn, session_id, owner):
                return None
            rows = conn.execute(
                "SELECT role, content, created_at FROM messages WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        return [
            (str(role), str(content), None if at is None else str(at))
            for role, content, at in rows
        ]

    def load_flags(self, session_id: str, owner: str | None = None) -> list[bool] | None:
        """Verification flag per message, in insert order. Legacy rows are false.

        None when the id is missing, or when `owner` does not match.
        """
        with self._connect() as conn:
            if not self._visible(conn, session_id, owner):
                return None
            rows = conn.execute(
                "SELECT unverified FROM messages WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        return [bool(flag) for (flag,) in rows]

    def append_user(self, session_id: str, question: str) -> None:
        """Record the investor question when a turn starts."""
        touched = _now_iso()
        with self._connect() as conn:
            had_user = conn.execute(
                "SELECT 1 FROM messages WHERE session_id = ? AND role = 'user' LIMIT 1",
                (session_id,),
            ).fetchone()
            conn.execute(
                """
                INSERT INTO messages (session_id, role, content, unverified, created_at)
                VALUES (?, 'user', ?, 0, ?)
                """,
                (session_id, question, touched),
            )
            if had_user is None:
                conn.execute(
                    """
                    UPDATE sessions SET display_name = ?
                    WHERE id = ? AND display_name IS NULL
                    """,
                    (session_title_from_question(question), session_id),
                )
            conn.execute(
                "UPDATE sessions SET activity_at = ? WHERE id = ?",
                (_now_iso(), session_id),
            )

    def message_tools(self, session_id: str) -> list[list[dict]]:
        """Tool rows aligned with `load`. Empty when that turn stored none."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT tools FROM messages WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        parsed: list[list[dict]] = []
        for (raw,) in rows:
            if not raw:
                parsed.append([])
                continue
            value = json.loads(raw)
            parsed.append(value if isinstance(value, list) else [])
        return parsed

    def append_assistant(
        self,
        session_id: str,
        answer: str,
        *,
        unverified: bool = False,
        tools: list[dict] | None = None,
    ) -> None:
        flag = 1 if unverified else 0
        touched = _now_iso()
        stored_tools = None
        if tools:
            stamped = []
            for row in tools:
                item = dict(row)
                if not item.get("at"):
                    item["at"] = touched
                stamped.append(item)
            stored_tools = json.dumps(stamped)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (session_id, role, content, unverified, created_at, tools)
                VALUES (?, 'assistant', ?, ?, ?, ?)
                """,
                (session_id, answer, flag, touched, stored_tools),
            )
            conn.execute(
                "UPDATE sessions SET activity_at = ? WHERE id = ?",
                (_now_iso(), session_id),
            )

    def append_exchange(
        self, session_id: str, question: str, answer: str, *, unverified: bool = False
    ) -> None:
        """Append one user question and the assistant answer, with that answer's flag."""
        self.append_user(session_id, question)
        self.append_assistant(session_id, answer, unverified=unverified)

    def _visible(self, conn: sqlite3.Connection, session_id: str, owner: str | None) -> bool:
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
        return found is not None

    def _listing_session(self, owner: str, listing_id: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM sessions WHERE owner = ? AND listing_id = ?",
                (owner, listing_id),
            ).fetchone()
        if row is None:
            return None
        return str(row[0])
