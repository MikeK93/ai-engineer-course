"""Semantic cache. Near vectors hit. A far vector, another prompt, and errors do not."""

import asyncio

import fakeredis

from src.agent.adapters.semantic_cache import lookup, remember, scope_key


def test_near_vector_hits_and_far_prompt_and_errors_miss():
    scope = scope_key(
        model="gemini",
        prompt_version="v1",
        autonomy="confirm",
        tool_fingerprint="search_corpus",
        index_version="i1",
    )
    other = scope_key(
        model="gemini",
        prompt_version="v2",
        autonomy="confirm",
        tool_fingerprint="search_corpus",
        index_version="i1",
    )
    assert scope != other
    near = [1.0, 0.0]
    also_near = [0.99, 0.1]
    far = [0.0, 1.0]

    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        await remember(client, scope, near, "The price is 2.", ttl=86400, error=False)
        assert await lookup(client, scope, also_near, min_cosine=0.9) == "The price is 2."
        assert await lookup(client, scope, far, min_cosine=0.9) is None
        assert await lookup(client, other, also_near, min_cosine=0.9) is None
        await remember(client, scope, near, "ERROR: boom", ttl=86400, error=True)
        await remember(client, scope, near, "", ttl=86400, error=False)
        stored = await client.lrange(f"sem:{scope}", 0, -1)
        assert len(stored) == 1
        assert "ERROR: boom" not in stored[0]
        assert await lookup(client, scope, also_near, min_cosine=None) is None

    asyncio.run(body())
