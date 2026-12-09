"""Golden Signals fields on structured request logs (success and 429)."""

import asyncio
import json
import logging

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.adapters.structured_log import AdmitContext, log_request
from src.agent.app.api import create_app, get_llm
from src.agent.domain.trace import StepRecord, Trace
from src.agent.domain.types import LlmReply


def _signals(payload: dict) -> dict:
    assert "golden_signals" in payload
    return payload["golden_signals"]


def test_success_log_carries_golden_signals(caplog):
    trace = Trace(
        question="q",
        answer="a",
        stop="answer",
        steps=[StepRecord(index=1, kind="model", name="llm", ms=3)],
        tokens_in=2,
        tokens_out=1,
        usd=0.01,
        ttft_ms=2,
    )
    with caplog.at_level(logging.INFO, logger="agent.request"):
        log_request(
            trace,
            trace_id="t1",
            e2e_ms=12.0,
            admit=AdmitContext(59, 0.5, 10.0),
        )
    payload = json.loads(caplog.records[-1].message)
    signals = _signals(payload)
    assert signals["latency"]["e2e_ms"] == 12.0
    assert signals["latency"]["ttft_ms"] == 2
    assert signals["traffic"] == 1
    assert signals["errors"]["rate_limit"] == 0
    assert signals["errors"]["guard_block"] == 0
    assert signals["errors"]["provider"] == 0
    assert signals["saturation"]["rate_limit_remaining"] == 59
    assert signals["saturation"]["budget_used_fraction"] == 0.05


class _FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="ok", tokens_in=1, tokens_out=1)


def test_ask_success_log_has_golden_signals(monkeypatch, caplog):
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
        asyncio.run(load_keys(app.state.redis, ["secret"]))
        with caplog.at_level(logging.INFO, logger="agent.request"):
            response = client.post(
                "/ask",
                json={"question": "What is NOI?"},
                headers={"Authorization": "Bearer secret"},
            )
    assert response.status_code == 200
    payload = json.loads(caplog.records[-1].message)
    signals = _signals(payload)
    assert signals["traffic"] == 1
    assert signals["latency"]["e2e_ms"] is not None
    assert signals["errors"]["rate_limit"] == 0


def test_rate_limit_response_logs_golden_signals(monkeypatch, caplog):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "1",
            "API_RATE_WINDOW_SECONDS": "60",
        }
    )
    app.dependency_overrides[get_llm] = lambda: _FakeLLM()
    headers = {"Authorization": "Bearer secret"}
    body = {"question": "What is NOI?"}
    with TestClient(app) as client:
        asyncio.run(load_keys(app.state.redis, ["secret"]))
        assert client.post("/ask", json=body, headers=headers).status_code == 200
        with caplog.at_level(logging.INFO, logger="agent.request"):
            blocked = client.post("/ask", json=body, headers=headers)
    assert blocked.status_code == 429
    payload = json.loads(caplog.records[-1].message)
    signals = _signals(payload)
    assert signals["traffic"] == 1
    assert signals["errors"]["rate_limit"] == 1
    assert signals["saturation"]["rate_limit_remaining"] == 0