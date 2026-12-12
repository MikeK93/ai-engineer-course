"""One shared async Redis client. Public API: `connect`, `close`, `lifespan`.

FastAPI's process lifespan calls `lifespan`. Tests pass `factory` so ping
does not open a real server.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from redis.asyncio import Redis
from redis.asyncio import from_url as redis_from_url

_client: Redis | None = None


def connect(url: str, *, factory: Callable[..., Redis] | None = None) -> Redis:
    """Return the process-wide client. The first call creates it."""
    global _client
    if _client is None:
        make = factory or redis_from_url
        _client = make(url, decode_responses=True)
    return _client


async def close() -> None:
    """Close the shared client, if `connect` created one."""
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


@asynccontextmanager
async def lifespan(url: str) -> AsyncIterator[Redis]:
    """Hold the shared client for one process, then close it."""
    client = connect(url)
    try:
        yield client
    finally:
        await close()
