"""GET /metrics — in-process Golden Signals snapshot."""

from datetime import datetime, timedelta, timezone

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash, load_keys
from tests.agent.investor_session import attach_investor
from src.agent.adapters.job_store import create
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply


class _FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="ok", tokens_in=1, tokens_out=1)


def test_metrics_returns_four_signal_groups(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "60",
            "API_RATE_WINDOW_SECONDS": "60",
        }
    )
    app.dependency_overrides[get_llm] = lambda: _FakeLLM()
    headers = {"Authorization": "Bearer secret"}
    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
        client.post("/ask", json={"question": "NOI?"}, headers=headers)
        response = client.get("/metrics", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"latency", "traffic", "errors", "saturation", "jobs"}
    assert set(body["jobs"]) == {
        "pending",
        "running",
        "needs_confirm",
        "needs_ocr",
        "done",
        "error",
        "duration_ms_p50",
    }
    assert body["traffic"]["requests"] >= 1
    assert "rate_limit" in body["errors"]


def test_queue_depth_and_budget_used_are_on_metrics(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "60",
            "API_RATE_WINDOW_SECONDS": "60",
        }
    )
    app.dependency_overrides[get_llm] = lambda: _FakeLLM()
    with TestClient(app) as client:
        before = client.get("/metrics").json()
        assert set(before) == {"latency", "traffic", "errors", "saturation", "jobs"}
        assert "queue_depth" in before["saturation"]
        assert "budget_used_usd" in before["saturation"]
        depth = before["saturation"]["queue_depth"]
        client.portal.call(
            lambda: create(app.state.redis, kind="listing-batch", total=1, questions=["one"])
        )
        client.portal.call(
            lambda: create(app.state.redis, kind="listing-batch", total=1, questions=["two"])
        )
        after = client.get("/metrics").json()
    assert after["saturation"]["queue_depth"] == depth + 2
    assert after["jobs"]["pending"] == before["jobs"]["pending"] + 2
    assert after["saturation"]["budget_used_usd"] is not None
    assert after["saturation"]["rate_limit"] == 60


def test_metrics_budget_is_todays_max_per_key(monkeypatch):
    """Yesterday and token counters stay out. The number is the hottest key, not the sum."""
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "60",
            "API_RATE_WINDOW_SECONDS": "60",
        }
    )
    today = datetime.now(timezone.utc).date()
    yesterday = (today - timedelta(days=1)).isoformat()
    day = today.isoformat()
    with TestClient(app) as client:
        client.portal.call(app.state.redis.set, f"budget:aaa:{day}", "3")
        client.portal.call(app.state.redis.set, f"budget:bbb:{day}", "7.5")
        client.portal.call(app.state.redis.set, f"budget:aaa:{yesterday}", "100")
        client.portal.call(app.state.redis.set, f"budget:aaa:{day}:tokens", "999")
        body = client.get("/metrics").json()["saturation"]
    assert body["budget_used_usd"] == 7.5
    assert body["budget_used_fraction"] == 0.75
    assert body["budget_cap_usd"] == 10