"""Exact response cache. The key includes the normalized question."""

import asyncio

import fakeredis

from src.agent.adapters.response_cache import cache_key, fetch, normalize_question, store


def test_same_inputs_hit_and_errors_are_not_written():
    assert normalize_question("  What   Is  the Price? ") == "what is the price?"
    hit = cache_key(
        question="  What   Is  the Price? ",
        model="gemini",
        prompt_version="v1",
        autonomy="confirm",
        tool_fingerprint="search_corpus",
    )
    same = cache_key(
        question="what is the price?",
        model="gemini",
        prompt_version="v1",
        autonomy="confirm",
        tool_fingerprint="search_corpus",
    )
    other = cache_key(
        question="what is the price?",
        model="gemini",
        prompt_version="v2",
        autonomy="confirm",
        tool_fingerprint="search_corpus",
    )
    assert hit == same
    assert other != hit

    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        await store(client, hit, "The price is 2.", ttl=86400, error=False)
        assert await fetch(client, hit) == "The price is 2."
        assert await fetch(client, other) is None
        ttl = await client.ttl(f"resp:{hit}")
        assert 0 < ttl <= 86400
        await store(client, other, "ERROR: boom", ttl=86400, error=True)
        assert await fetch(client, other) is None
        stored = [await client.get(name) for name in await client.keys("*")]
        assert "ERROR: boom" not in stored

    asyncio.run(body())
