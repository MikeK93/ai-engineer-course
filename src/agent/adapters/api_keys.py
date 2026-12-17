"""Bearer tokens stored as sha256 hashes. Public API: `key_hash`, `mint_key_hash`, `load_keys`, `load_hashes`, `lookup`, `create_key`, `list_key_ids`, `has_key`, `forget`, `revoke_key`.

Redis set `api_keys` is the fast copy. SQLite is the durable copy.
Hash `api_key_owners` maps a created key id to the sha256 of the bearer that created it.
`load_keys` adds no owner field, so seeded keys authenticate, appear in no list, and cannot be revoked here.
The raw token never becomes a key or a value. `create_key` returns it once; callers must not log it.
"""

import hashlib
import secrets
from collections.abc import Iterable

_SET = "api_keys"
_OWNERS = "api_key_owners"


class AuthDenied(Exception):
    """The bearer hash is not in the store."""

    status = 401

    def __init__(self) -> None:
        super().__init__("unknown api key")


def key_hash(token: str) -> str:
    """Stable sha256 hex of the bearer token."""
    return hashlib.sha256(token.encode()).hexdigest()


def mint_key_hash() -> str:
    """sha256 of a new token. The token is discarded here and is not stored."""
    return key_hash(secrets.token_urlsafe(32))


async def load_keys(client, tokens: Iterable[str]) -> None:
    """Replace nothing; add each token's hash to the known set."""
    hashes = [key_hash(token) for token in tokens]
    if hashes:
        await client.sadd(_SET, *hashes)


async def load_hashes(client, rows: Iterable[tuple[str, str | None]]) -> None:
    """Copy persisted hashes into Redis. A client with no `sadd` is left alone."""
    sadd = getattr(client, "sadd", None)
    if sadd is None:
        return
    items = list(rows)
    digests = [digest for digest, _owner in items]
    if digests:
        await sadd(_SET, *digests)
    hset = getattr(client, "hset", None)
    if hset is None:
        return
    for digest, owner in items:
        if owner:
            await hset(_OWNERS, digest, owner)


async def lookup(client, token: str, store=None) -> str:
    """Return the hash when Redis or `store` knows it. Raise `AuthDenied` (401) otherwise.

    A store hit is written back into Redis.
    """
    digest = key_hash(token)
    if await client.sismember(_SET, digest):
        return digest
    if store is not None and store.contains(digest):
        await client.sadd(_SET, digest)
        owner = store.owner(digest)
        if owner:
            await client.hset(_OWNERS, digest, owner)
        return digest
    raise AuthDenied()


async def create_key(client, owner: str) -> tuple[str, str]:
    """Add one hash owned by `owner` (caller sha256). Returns `(key_id, raw)`. The raw token is not stored."""
    raw = secrets.token_urlsafe(32)
    digest = key_hash(raw)
    await client.sadd(_SET, digest)
    await client.hset(_OWNERS, digest, owner)
    return digest, raw


async def has_key(client, key_id: str, store=None) -> bool:
    """True when this id is a stored hash. Does not reveal a raw bearer."""
    if await client.sismember(_SET, key_id):
        return True
    return store is not None and store.contains(key_id)


async def list_key_ids(client, owner: str) -> list[str]:
    """Ids this owner created. Other callers and seeded keys are left out. Never a raw bearer."""
    found = await client.hgetall(_OWNERS)
    return sorted(key_id for key_id, owned_by in found.items() if owned_by == owner)


async def forget(client, key_id: str) -> None:
    """Drop one hash from the Redis copy. The durable row is removed separately."""
    await client.srem(_SET, key_id)
    await client.hdel(_OWNERS, key_id)


async def revoke_key(client, key_id: str, owner: str) -> bool:
    """Remove one hash when `owner` created it. False when it is missing or owned by someone else."""
    if await client.hget(_OWNERS, key_id) != owner:
        return False
    await client.srem(_SET, key_id)
    await client.hdel(_OWNERS, key_id)
    return True
