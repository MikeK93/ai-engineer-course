"""GET /api-keys/me and GET /api-keys/{key_id}. The body has no raw secret."""

import hashlib
import time
from datetime import datetime, timezone

import fakeredis
from fastapi.testclient import TestClient

from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply

_ADMIN = "admin-token"
_FIELDS = {
    "id",
    "role",
    "spent_usd",
    "cap_usd",
    "limit",
    "remaining",
    "window_seconds",
}


class FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="ok", tokens_in=1, tokens_out=1)


def _no_secret(body: dict, *secrets: str) -> None:
    assert set(body) == _FIELDS
    blob = str(body)
    for secret in secrets:
        assert secret not in blob


def test_key_detail_for_caller_and_admin(tmp_path, monkeypatch):
    now = 1_700_000_000.0
    monkeypatch.setattr(time, "time", lambda: now)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "60",
            "API_RATE_WINDOW_SECONDS": "60",
            "API_KEY_DB": str(tmp_path / "keys.sqlite"),
            "API_ADMIN_TOKEN": _ADMIN,
        }
    )
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    admin = {"Authorization": f"Bearer {_ADMIN}"}
    day = datetime.now(timezone.utc).date().isoformat()
    bucket = int(now // 60)

    with TestClient(app) as client:
        assert client.get("/api-keys/me").status_code == 401
        unknown = client.get(
            "/api-keys/me", headers={"Authorization": "Bearer missing-key"}
        )
        assert unknown.status_code == 401

        created = client.post("/api-keys", headers=admin)
        assert created.status_code == 200
        raw = created.json()["key"]
        key_id = created.json()["id"]
        other = client.post("/api-keys", headers=admin).json()["id"]
        assert other != key_id
        client.portal.call(redis.set, f"budget:{key_id}:{day}", "1.5")
        client.portal.call(redis.set, f"rate:{key_id}:{bucket}", "4")
        user = {"Authorization": f"Bearer {raw}"}

        me = client.get("/api-keys/me", headers=user)
        assert me.status_code == 200
        assert me.json() == {
            "id": key_id,
            "role": "user",
            "spent_usd": 1.5,
            "cap_usd": 10.0,
            "limit": 60,
            "remaining": 56,
            "window_seconds": 60,
        }
        _no_secret(me.json(), raw, _ADMIN)
        assert client.portal.call(redis.get, f"rate:{key_id}:{bucket}") == "4"

        admin_id = hashlib.sha256(_ADMIN.encode()).hexdigest()
        admin_rate = f"rate:{admin_id}:{bucket}"
        before = client.portal.call(redis.get, admin_rate)
        admin_me = client.get("/api-keys/me", headers=admin)
        assert admin_me.status_code == 200
        assert client.portal.call(redis.get, admin_rate) == before
        admin_body = admin_me.json()
        assert admin_body["id"] == admin_id
        assert admin_body["role"] == "admin"
        assert admin_body["cap_usd"] == 10.0
        assert admin_body["limit"] == 60
        assert admin_body["window_seconds"] == 60
        assert admin_body["remaining"] == 60 - int(before or 0)
        _no_secret(admin_body, raw, _ADMIN)
        assert _ADMIN not in admin_me.text

        seen = client.get(f"/api-keys/{key_id}", headers=admin)
        assert seen.status_code == 200
        assert seen.json()["id"] == key_id
        assert seen.json()["role"] == "user"
        assert seen.json()["spent_usd"] == 1.5
        assert seen.json()["remaining"] == 56
        _no_secret(seen.json(), raw, _ADMIN)
        assert raw not in seen.text

        denied = client.get(f"/api-keys/{other}", headers=user)
        assert denied.status_code == 403
        assert raw not in denied.text

        missing = client.get("/api-keys/not-a-key", headers=admin)
        assert missing.status_code == 404
