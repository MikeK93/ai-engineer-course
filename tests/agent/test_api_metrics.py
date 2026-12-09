"""GET /metrics — in-process Golden Signals snapshot."""

import asyncio

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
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
        asyncio.run(load_keys(app.state.redis, ["secret"]))
        client.post("/ask", json={"question": "NOI?"}, headers=headers)
        response = client.get("/metrics", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"latency", "traffic", "errors", "saturation"}
    assert body["traffic"]["requests"] >= 1
    assert "rate_limit" in body["errors"]