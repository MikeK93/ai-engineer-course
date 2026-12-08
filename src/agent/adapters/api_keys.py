"""Bearer tokens stored as sha256 hashes. Public API: `key_hash`, `load_keys`, `lookup`, `create_key`, `list_key_ids`, `revoke_key`.

Redis set `api_keys` holds every digest that may authenticate.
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


async def load_keys(client, tokens: Iterable[str]) -> None:
    """Replace nothing; add each token's hash to the known set."""
    hashes = [key_hash(token) for token in tokens]
    if hashes:
        await client.sadd(_SET, *hashes)


async def lookup(client, token: str) -> str:
    """Return the hash when it is known. Raise `AuthDenied` (401) otherwise."""
    digest = key_hash(token)
    if not await client.sismember(_SET, digest):
        raise AuthDenied()
    return digest


async def create_key(client, owner: str) -> tuple[str, str]:
    """Add one hash owned by `owner` (caller sha256). Returns `(key_id, raw)`. The raw token is not stored."""
    raw = secrets.token_urlsafe(32)
    digest = key_hash(raw)
    await client.sadd(_SET, digest)
    await client.hset(_OWNERS, digest, owner)
    return digest, raw


async def list_key_ids(client, owner: str) -> list[str]:
    """Ids this owner created. Other callers and seeded keys are left out. Never a raw bearer."""
    found = await client.hgetall(_OWNERS)
    return sorted(key_id for key_id, owned_by in found.items() if owned_by == owner)


async def revoke_key(client, key_id: str, owner: str) -> bool:
    """Remove one hash when `owner` created it. False when it is missing or owned by someone else."""
    if await client.hget(_OWNERS, key_id) != owner:
        return False
    await client.srem(_SET, key_id)
    await client.hdel(_OWNERS, key_id)
    return True
