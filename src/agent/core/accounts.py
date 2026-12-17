"""Create a user and one key hash. Public API: `AccountError`, `bootstrap_admin`, `register`.

The caller supplies the key hash from `mint_key_hash`. This module does not
return or store the raw key. Later users are created only by an Admin.
"""

import uuid

from src.agent.core.passwords import hash_password
from src.agent.domain.user import Role, User


class AccountError(Exception):
    """`reason` is `forbidden`, `role`, or `taken`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def bootstrap_admin(store, *, username: str, password: str, key_hash: str) -> User | None:
    """Insert the startup Admin when the store has none. None when an Admin already exists."""
    if store.has_admin():
        return None
    return _insert(store, username=username, password=password, role="Admin", key_hash=key_hash)


def register(
    store,
    actor: User,
    *,
    username: str,
    password: str,
    role: Role,
    key_hash: str,
) -> User:
    """An Admin inserts one user. The key hash is the caller's new digest."""
    if actor.role != "Admin":
        raise AccountError("forbidden")
    return _insert(store, username=username, password=password, role=role, key_hash=key_hash)


def _insert(store, *, username: str, password: str, role: Role, key_hash: str) -> User:
    if store.by_username(username) is not None:
        raise AccountError("taken")
    salt, digest = hash_password(password)
    user = User(
        id=uuid.uuid4().hex,
        username=username,
        password_salt=salt,
        password_hash=digest,
        role=role,
        key_hash=key_hash,
    )
    store.save(user)
    return user
