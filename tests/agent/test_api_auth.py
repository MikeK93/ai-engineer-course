"""Auth tiers. Public routes skip the bearer. User keys call the agent. Only the seeded admin manages keys."""

import asyncio

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply

_ADMIN = "admin-token"


class _FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="ok", tokens_in=1, tokens_out=1)


def test_routes_follow_public_user_and_admin(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_DB": str(tmp_path / "keys.sqlite"),
            "API_ADMIN_TOKEN": _ADMIN,
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "60",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        }
    )
    app.dependency_overrides[get_llm] = lambda: _FakeLLM()
    admin = {"Authorization": f"Bearer {_ADMIN}"}

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/metrics").status_code == 200
        assert client.post("/ask", json={"question": "What is NOI?"}).status_code == 401
        assert client.post("/ask", json={"question": "What is NOI?"}, headers={"Authorization": "Bearer unknown-key"}).status_code == 401
        assert client.post("/api-keys").status_code == 401

        created = client.post("/api-keys", headers=admin)
        assert created.status_code == 200
        raw = created.json()["key"]
        key_id = created.json()["id"]
        assert raw and key_id and raw != key_id
        user = {"Authorization": f"Bearer {raw}"}

        assert client.post("/ask", json={"question": "What is NOI?"}, headers=user).status_code == 200
        assert client.post("/sessions", headers=user).status_code == 200
        listed = client.get("/api-keys", headers=admin)
        assert listed.status_code == 200
        assert key_id in listed.text
        assert raw not in listed.text
        assert _ADMIN not in listed.text
        assert client.get("/api-keys", headers=user).status_code == 403
        assert client.post("/api-keys", headers=user).status_code == 403
        assert client.delete(f"/api-keys/{key_id}", headers=user).status_code == 403
        removed = client.delete(f"/api-keys/{key_id}", headers=admin)
        assert removed.status_code == 200
        assert client.post("/ask", json={"question": "What is NOI?"}, headers=user).status_code == 401

    stored = (tmp_path / "keys.sqlite").read_bytes().decode("utf-8", errors="ignore")
    assert _ADMIN not in stored
    assert raw not in stored
