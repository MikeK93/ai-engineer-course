"""Shared async Redis client. Tests use fakeredis, not a server."""

import asyncio

import fakeredis

from src.agent.adapters.redis_pool import close, connect, lifespan


def _fake(url: str, **_kwargs):
    return fakeredis.FakeAsyncRedis(decode_responses=True)


def test_fakeredis_ping_is_one_shared_client():
    async def body() -> None:
        try:
            client = connect("redis://unused", factory=_fake)
            assert await client.ping() is True
            assert connect("redis://other") is client
            async with lifespan("redis://unused") as shared:
                assert shared is client
                assert await shared.ping() is True
        finally:
            await close()

    asyncio.run(body())
