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


def test_create_list_and_revoke_hide_the_raw_key(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_KEY_DB": str(tmp_path / "keys.sqlite"),
            "API_ADMIN_TOKEN": "admin-token",
        }
    )
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    headers = {"Authorization": "Bearer admin-token"}

    with TestClient(app) as client:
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
        assert "admin-token" not in listed.text
        used = client.get("/api-keys", headers={"Authorization": f"Bearer {raw}"})
        assert used.status_code == 403
        removed = client.delete(f"/api-keys/{key_id}", headers=headers)
        assert removed.status_code == 200
        gone = client.get("/api-keys", headers={"Authorization": f"Bearer {raw}"})
        assert gone.status_code == 401
        again = client.get("/api-keys", headers=headers)
        assert key_id not in again.text
        missing = client.delete(f"/api-keys/{key_id}", headers=headers)
        assert missing.status_code == 404


def test_user_key_cannot_list_or_revoke(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_KEY_DB": str(tmp_path / "keys.sqlite"),
            "API_ADMIN_TOKEN": "admin-token",
        }
    )
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    admin = {"Authorization": "Bearer admin-token"}
    user = {"Authorization": "Bearer beta"}

    with TestClient(app) as client:
        asyncio.run(load_keys(app.state.redis, ["beta"]))
        created = client.post("/api-keys", headers=admin)
        assert created.status_code == 200
        raw = created.json()["key"]
        key_id = created.json()["id"]
        assert client.post("/api-keys", headers=user).status_code == 403
        assert client.get("/api-keys", headers=user).status_code == 403
        assert client.delete(f"/api-keys/{key_id}", headers=user).status_code == 403
        listed = client.get("/api-keys", headers=admin)
        assert listed.status_code == 200
        assert key_id in listed.text
        assert raw not in listed.text
        assert "admin-token" not in listed.text
        assert hashlib.sha256(b"admin-token").hexdigest() not in listed.text
        assert hashlib.sha256(b"beta").hexdigest() not in listed.text
