"""Fixed-window rate limit. Public API: `hit`, `peek`, `clear`, `fill`.

INCR and EXPIRE share one pipeline so the counter always has a TTL.
The Redis key contains the api-key hash. `peek` reads that counter and does not INCR.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class RateDecision:
    status: int
    headers: dict[str, str]
    count: int = 0
    limit: int = 0


@dataclass(frozen=True)
class RateWindow:
    limit: int
    remaining: int
    window_seconds: int


def _bucket_key(key_hash: str, window_seconds: int, now: float) -> str:
    bucket = int(now // window_seconds)
    return f"rate:{key_hash}:{bucket}"


async def peek(
    client,
    key_hash: str,
    *,
    limit: int,
    window_seconds: int,
    now: float,
) -> RateWindow:
    """Current window without INCR. A missing counter leaves the full limit."""
    raw = await client.get(_bucket_key(key_hash, window_seconds, now))
    count = int(raw) if raw else 0
    return RateWindow(
        limit=limit,
        remaining=max(0, limit - count),
        window_seconds=window_seconds,
    )


async def hit(
    client,
    key_hash: str,
    *,
    limit: int,
    window_seconds: int,
    now: float,
) -> RateDecision:
    """Allow up to `limit` hits in the current window. The next one is 429."""
    redis_key = _bucket_key(key_hash, window_seconds, now)
    pipe = client.pipeline()
    pipe.incr(redis_key)
    pipe.expire(redis_key, window_seconds)
    count, _expired = await pipe.execute()
    hits = int(count)
    if hits <= limit:
        return RateDecision(200, {}, count=hits, limit=limit)
    remaining = window_seconds - (now % window_seconds)
    retry_after = max(1, math.ceil(remaining))
    return RateDecision(
        429, {"Retry-After": str(retry_after)}, count=hits, limit=limit
    )


async def clear(client, key_hash: str, *, window_seconds: int, now: float) -> None:
    """Drop this window so the next hit starts from zero."""
    await client.delete(_bucket_key(key_hash, window_seconds, now))


async def fill(client, key_hash: str, *, limit: int, window_seconds: int, now: float) -> None:
    """Use up the window. The next hit is denied until it rolls."""
    await client.set(_bucket_key(key_hash, window_seconds, now), limit, ex=window_seconds)
