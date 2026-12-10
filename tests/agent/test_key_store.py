"""API key hashes persist in SQLite. Redis is refilled from that file."""

import asyncio
import hashlib

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_hashes, lookup
from src.agent.adapters.key_store import SqliteKeyStore, seed_admin
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply


class FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="ok", tokens_in=1, tokens_out=1)


def test_store_keeps_the_hash_and_not_the_token(tmp_path):
    raw = "admin-token"
    digest = hashlib.sha256(raw.encode()).hexdigest()
    path = tmp_path / "keys.sqlite"
    store = SqliteKeyStore(path)
    assert seed_admin(store, "  ") is None
    assert seed_admin(store, "<REPLACE_ME>") is None
    assert seed_admin(store, raw) == digest

    text = path.read_bytes().decode("utf-8", errors="ignore")
    assert raw not in text
    assert digest in text
    again = SqliteKeyStore(path)
    assert again.contains(digest)
    assert again.owner(digest) is None


def test_empty_redis_loads_hashes_from_the_store(tmp_path):
    store = SqliteKeyStore(tmp_path / "keys.sqlite")
    admin = hashlib.sha256(b"admin-token").hexdigest()
    created = hashlib.sha256(b"created-token").hexdigest()
    store.add(admin, None)
    store.add(created, admin)

    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        await load_hashes(client, store.rows())
        assert await client.sismember("api_keys", admin)
        assert await client.sismember("api_keys", created)
        assert await client.hget("api_key_owners", created) == admin
        assert await client.hget("api_key_owners", admin) is None
        await client.delete("api_keys", "api_key_owners")
        assert await lookup(client, "created-token", store) == created
        assert await client.sismember("api_keys", created)

    asyncio.run(body())


def test_admin_token_and_created_key_survive_a_new_redis(tmp_path, monkeypatch):
    path = tmp_path / "keys.sqlite"
    env = {
        "REDIS_URL": "redis://example/0",
        "API_KEY_BUDGET_USD": "10",
        "API_KEY_DB": str(path),
        "API_ADMIN_TOKEN": "admin-token",
    }
    redis_a = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis_a)
    app = create_app(environ=env)
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    headers = {"Authorization": "Bearer admin-token"}

    with TestClient(app) as client:
        created = client.post("/api-keys", headers=headers)
        assert created.status_code == 200
        raw = created.json()["key"]
        key_id = created.json()["id"]

    text = path.read_bytes().decode("utf-8", errors="ignore")
    assert "admin-token" not in text
    assert raw not in text

    redis_b = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis_b)
    app = create_app(environ=env)
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    with TestClient(app) as client:
        listed = client.get("/api-keys", headers=headers)
        assert listed.status_code == 200
        assert key_id in listed.text
        assert raw not in listed.text
        used = client.get("/api-keys", headers={"Authorization": f"Bearer {raw}"})
        assert used.status_code == 200
        removed = client.delete(f"/api-keys/{key_id}", headers=headers)
        assert removed.status_code == 200

    redis_c = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis_c)
    app = create_app(environ=env)
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    with TestClient(app) as client:
        gone = client.get("/api-keys", headers={"Authorization": f"Bearer {raw}"})
        assert gone.status_code == 401
