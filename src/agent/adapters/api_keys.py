"""Bearer tokens stored as sha256 hashes. Public API: `key_hash`, `load_keys`, `lookup`.

Redis holds only the digest. The raw token never becomes a key or a value.
"""

import hashlib
from collections.abc import Iterable

_SET = "api_keys"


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
