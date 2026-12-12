"""Exact response cache. The key includes the normalized question."""

import asyncio
import logging
import os
from pathlib import Path

import fakeredis

from src.agent.adapters.response_cache import cache_key, fetch, index_version, normalize_question, store
from src.agent.adapters.semantic_cache import scope_key

_REPO = Path(__file__).resolve().parents[2]


def test_changed_index_version_misses(tmp_path):
    """A new index version misses. Dropping the field from either key makes this fail."""
    base = dict(model="m", prompt_version="v1", autonomy="confirm", tool_fingerprint="t")
    old = cache_key(question="q", index_version="idx1", **base)
    new = cache_key(question="q", index_version="idx2", **base)
    assert old != new
    assert scope_key(index_version="idx1", **base) != scope_key(index_version="idx2", **base)

    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        await store(client, old, "stale", ttl=60, error=False)
        assert await fetch(client, new) is None

    asyncio.run(body())

    (tmp_path / "collection").mkdir()
    data = tmp_path / "collection" / "data.bin"
    data.write_text("a")
    env = {"CORPUS_INDEX_DIR": str(tmp_path)}
    first = index_version(env)
    assert first == index_version(env)
    data.write_text("rebuilt")
    os.utime(data, ns=(1, 1))
    assert index_version(env) != first
    assert index_version({**env, "CORPUS_INDEX_VERSION": "pin"}) == "pin"


def test_missing_index_falls_back_to_zero_and_warns(caplog, tmp_path):
    """An empty or absent index is version 0, and that fallback is logged."""
    missing = tmp_path / "no-index"
    with caplog.at_level(logging.WARNING):
        assert index_version({"CORPUS_INDEX_DIR": str(missing)}) == "0"
    assert any(record.levelno >= logging.WARNING and "0" in record.message for record in caplog.records)


def test_compose_api_mounts_the_index_read_only():
    """The api service must see index_hw03 or every cache key stays on version 0."""
    text = (_REPO / "compose.yaml").read_text(encoding="utf-8")
    api = text.split("\n  api:", 1)[1].split("\n  job-worker:", 1)[0]
    assert "CORPUS_INDEX_DIR:" in api
    assert "index_hw03" in api
    assert ":ro" in api


def test_same_inputs_hit_and_errors_are_not_written():
    assert normalize_question("  What   Is  the Price? ") == "what is the price?"
    hit = cache_key(
        question="  What   Is  the Price? ",
        model="gemini",
        prompt_version="v1",
        autonomy="confirm",
        tool_fingerprint="search_corpus",
        index_version="i1",
    )
    same = cache_key(
        question="what is the price?",
        model="gemini",
        prompt_version="v1",
        autonomy="confirm",
        tool_fingerprint="search_corpus",
        index_version="i1",
    )
    other = cache_key(
        question="what is the price?",
        model="gemini",
        prompt_version="v2",
        autonomy="confirm",
        tool_fingerprint="search_corpus",
        index_version="i1",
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
