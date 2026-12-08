"""POST/GET/DELETE /api-keys. The list never includes the raw bearer."""

import asyncio
import hashlib

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply


class FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="ok", tokens_in=1, tokens_out=1)


def test_create_list_and_revoke_hide_the_raw_key(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(environ={"REDIS_URL": "redis://example/0", "API_KEY_BUDGET_USD": "10"})
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    headers = {"Authorization": "Bearer secret"}

    with TestClient(app) as client:
        asyncio.run(load_keys(app.state.redis, ["secret"]))
        denied = client.post("/api-keys")
        assert denied.status_code == 401
        created = client.post("/api-keys", headers=headers)
        assert created.status_code == 200
        raw = created.json()["key"]
        key_id = created.json()["id"]
        assert raw
        assert key_id == hashlib.sha256(raw.encode()).hexdigest()
        assert raw != key_id
        listed = client.get("/api-keys", headers=headers)
        assert listed.status_code == 200
        assert raw not in listed.text
        assert key_id in listed.text
        assert "secret" not in listed.text
        used = client.get("/api-keys", headers={"Authorization": f"Bearer {raw}"})
        assert used.status_code == 200
        removed = client.delete(f"/api-keys/{key_id}", headers=headers)
        assert removed.status_code == 200
        gone = client.get("/api-keys", headers={"Authorization": f"Bearer {raw}"})
        assert gone.status_code == 401
        again = client.get("/api-keys", headers=headers)
        assert key_id not in again.text
        missing = client.delete(f"/api-keys/{key_id}", headers=headers)
        assert missing.status_code == 404


def test_caller_lists_and_revokes_only_keys_it_created(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(environ={"REDIS_URL": "redis://example/0", "API_KEY_BUDGET_USD": "10"})
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    caller_a = {"Authorization": "Bearer alpha"}
    caller_b = {"Authorization": "Bearer beta"}

    with TestClient(app) as client:
        asyncio.run(load_keys(app.state.redis, ["alpha", "beta"]))
        created = client.post("/api-keys", headers=caller_a)
        assert created.status_code == 200
        raw = created.json()["key"]
        key_id = created.json()["id"]
        assert key_id == hashlib.sha256(raw.encode()).hexdigest()
        listed_b = client.get("/api-keys", headers=caller_b)
        assert listed_b.status_code == 200
        assert key_id not in listed_b.text
        assert raw not in listed_b.text
        denied = client.delete(f"/api-keys/{key_id}", headers=caller_b)
        assert denied.status_code == 404
        listed_a = client.get("/api-keys", headers=caller_a)
        assert listed_a.status_code == 200
        assert key_id in listed_a.text
        assert raw not in listed_a.text
        seeded_a = hashlib.sha256(b"alpha").hexdigest()
        seeded_b = hashlib.sha256(b"beta").hexdigest()
        assert seeded_a not in listed_a.text
        assert seeded_b not in listed_a.text
        assert seeded_a not in listed_b.text
        removed = client.delete(f"/api-keys/{key_id}", headers=caller_a)
        assert removed.status_code == 200
        after = client.get("/api-keys", headers=caller_a)
        assert key_id not in after.text
        assert raw not in after.text
        missing = client.delete(f"/api-keys/{key_id}", headers=caller_a)
        assert missing.status_code == 404
        still_b = client.get("/api-keys", headers=caller_b)
        assert still_b.status_code == 200
