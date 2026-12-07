"""Fixed-window rate limit. The Redis key is the api-key hash, not the raw token."""

import asyncio

import fakeredis

from src.agent.adapters.api_keys import key_hash
from src.agent.adapters.rate_limit import hit


def test_request_past_limit_is_429_with_retry_after():
    raw = "raw-token"
    digest = key_hash(raw)
    now = 1000.0
    window = 60
    limit = 2

    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        kwargs = {
            "limit": limit,
            "window_seconds": window,
            "now": now,
        }
        first = await hit(client, digest, **kwargs)
        second = await hit(client, digest, **kwargs)
        third = await hit(client, digest, **kwargs)
        assert first.status == 200 and first.headers == {}
        assert second.status == 200
        names = await client.keys("*")
        assert names
        assert all(digest in name for name in names)
        assert all(raw not in name for name in names)
        assert await client.ttl(names[0]) > 0
        assert third.status == 429
        assert third.headers["Retry-After"] == "20"

    asyncio.run(body())
