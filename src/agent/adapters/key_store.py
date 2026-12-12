"""SQLite record of API-key hashes. Public API: `SqliteKeyStore`, `seed_admin`.

`digest` is the sha256 of a bearer token. `owner` is the sha256 of the token
that created it, or NULL for the env seed. The bearer itself is never written.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from src.agent.adapters.api_keys import key_hash

_PLACEHOLDER = "<REPLACE_ME>"


class SqliteKeyStore:
    """One file of key hashes. Each call opens a short connection."""

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS api_keys (digest TEXT PRIMARY KEY, owner TEXT)"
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

    def add(self, digest: str, owner: str | None) -> None:
        """Insert the hash. An existing row is left as it was."""
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO api_keys (digest, owner) VALUES (?, ?)",
                (digest, owner),
            )

    def remove(self, digest: str) -> None:
        """Drop one hash."""
        with self._connect() as conn:
            conn.execute("DELETE FROM api_keys WHERE digest = ?", (digest,))

    def contains(self, digest: str) -> bool:
        """True when this hash is stored."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM api_keys WHERE digest = ?",
                (digest,),
            ).fetchone()
        return row is not None

    def owner(self, digest: str) -> str | None:
        """Owner hash, or None for a seed and for an unknown digest."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT owner FROM api_keys WHERE digest = ?",
                (digest,),
            ).fetchone()
        if row is None:
            return None
        return row[0]

    def rows(self) -> list[tuple[str, str | None]]:
        """Every `(digest, owner)` row."""
        with self._connect() as conn:
            found = conn.execute("SELECT digest, owner FROM api_keys").fetchall()
        return [(str(digest), owner) for digest, owner in found]


def seed_admin(store: SqliteKeyStore, token: str) -> str | None:
    """Store the sha256 of `token`. Blank and `<REPLACE_ME>` store nothing."""
    raw = token.strip()
    if not raw or raw == _PLACEHOLDER:
        return None
    digest = key_hash(raw)
    store.add(digest, None)
    return digest
