"""API key hashes in Redis. The raw bearer token is never stored."""

import asyncio
import hashlib

import fakeredis

from src.agent.adapters.api_keys import AuthDenied, key_hash, load_keys, lookup


def test_hash_is_stable_and_unknown_key_is_401():
    raw = "gateway-secret"
    digest = hashlib.sha256(raw.encode()).hexdigest()

    async def body() -> None:
        assert key_hash(raw) == digest
        assert key_hash(raw) == key_hash(raw)
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        await load_keys(client, [raw])
        stored = await client.smembers("api_keys")
        assert stored == {digest}
        dumped = " ".join(await client.keys("*"))
        for member in stored:
            dumped += " " + member
        assert raw not in dumped
        assert await lookup(client, raw) == digest
        try:
            await lookup(client, "missing")
        except AuthDenied as denied:
            assert denied.status == 401
        else:
            raise AssertionError("missing key was accepted")

    asyncio.run(body())
