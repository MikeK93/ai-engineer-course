"""Fixed-window rate limit. Public API: `hit`.

INCR and EXPIRE share one pipeline so the counter always has a TTL.
The Redis key contains the api-key hash.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class RateDecision:
    status: int
    headers: dict[str, str]
    count: int = 0
    limit: int = 0


async def hit(
    client,
    key_hash: str,
    *,
    limit: int,
    window_seconds: int,
    now: float,
) -> RateDecision:
    """Allow up to `limit` hits in the current window. The next one is 429."""
    bucket = int(now // window_seconds)
    redis_key = f"rate:{key_hash}:{bucket}"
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
