"""SQLite users. Public API: `SqliteUserStore`.

One file. The password and the raw API key are not columns.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from src.agent.domain.user import User

_ROW = "id, username, password_salt, password_hash, role, key_hash"


class SqliteUserStore:
    """One file of users. Each call opens a short connection."""

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    key_hash TEXT NOT NULL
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

    def save(self, user: User) -> None:
        """Insert one user. A duplicate username or id is an error."""
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO users ({_ROW}) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    user.id,
                    user.username,
                    user.password_salt,
                    user.password_hash,
                    user.role,
                    user.key_hash,
                ),
            )

    def by_id(self, user_id: str) -> User | None:
        """The user with this id, or None."""
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {_ROW} FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return _user(row)

    def by_username(self, username: str) -> User | None:
        """The user with this username, or None."""
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {_ROW} FROM users WHERE username = ?",
                (username,),
            ).fetchone()
        return _user(row)

    def has_admin(self) -> bool:
        """True when a stored user has the Admin role."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM users WHERE role = ? LIMIT 1",
                ("Admin",),
            ).fetchone()
        return row is not None

    def all(self) -> list[User]:
        """Every account, ordered by username."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_ROW} FROM users ORDER BY username"
            ).fetchall()
        return [user for row in rows if (user := _user(row)) is not None]

    def set_password(self, user_id: str, password_salt: str, password_hash: str) -> bool:
        """Replace the salt and hash. False when `user_id` is missing."""
        with self._connect() as conn:
            found = conn.execute(
                "SELECT 1 FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if found is None:
                return False
            conn.execute(
                "UPDATE users SET password_salt = ?, password_hash = ? WHERE id = ?",
                (password_salt, password_hash, user_id),
            )
        return True


def _user(row: tuple | None) -> User | None:
    if row is None:
        return None
    return User(
        id=row[0],
        username=row[1],
        password_salt=row[2],
        password_hash=row[3],
        role=row[4],
        key_hash=row[5],
    )
