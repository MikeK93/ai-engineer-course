"""Golden Signals fields on structured request logs (success and 429)."""

import asyncio
import json
import logging
from pathlib import Path

import fakeredis
import pytest
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash, load_keys
from tests.agent.investor_session import attach_investor
from src.agent.adapters.llm_litellm import LiteLlm, LlmUnavailable
from src.agent.adapters.structured_log import AdmitContext, log_request, metrics_snapshot
from src.agent.app.api import create_app, get_llm
from src.agent.domain.trace import StepRecord, Trace
from src.agent.domain.types import LlmReply, Message


def _signals(payload: dict) -> dict:
    assert "golden_signals" in payload
    return payload["golden_signals"]


def test_readme_documents_dont_know_share():
    production = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
    production = production.split("# Production", 1)[1]
    assert "traffic.dont_know_share" in production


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
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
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
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
        assert client.post("/ask", json=body, headers=headers).status_code == 200
        with caplog.at_level(logging.INFO, logger="agent.request"):
            blocked = client.post("/ask", json=body, headers=headers)
    assert blocked.status_code == 429
    payload = json.loads(caplog.records[-1].message)
    signals = _signals(payload)
    assert signals["traffic"] == 1
    assert signals["errors"]["rate_limit"] == 1
    assert signals["saturation"]["rate_limit_remaining"] == 0


class _StatusError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(str(status_code))
        self.status_code = status_code


def _request_lines(directory: Path) -> list[str]:
    matches = list(directory.glob("log_*.json"))
    if not matches:
        return []
    return matches[0].read_text(encoding="utf-8").splitlines()


def test_primary_429_then_fallback_failure_counts_and_logs(monkeypatch, tmp_path):
    monkeypatch.setenv("GATEWAY_LOG_DIR", str(tmp_path))
    models: list[str] = []

    async def acomplete(**kwargs):
        models.append(kwargs["model"])
        if kwargs["model"] == "primary":
            raise _StatusError(429)
        raise _StatusError(503)

    llm = LiteLlm(model="primary", fallback_model="fallback", acomplete=acomplete)
    before = metrics_snapshot()["errors"]["provider"]
    with pytest.raises(LlmUnavailable):
        asyncio.run(llm.achat([Message(role="user", content="hi")], []))
    assert models == ["primary", "fallback"]
    assert metrics_snapshot()["errors"]["provider"] - before >= 2
    rows = [json.loads(line) for line in _request_lines(tmp_path) if line.strip()]
    failed = [row for row in rows if row.get("stop") == "provider_error"]
    assert len(failed) == 1


def test_blocked_and_abstaining_requests_move_guard_and_dont_know():
    before = metrics_snapshot()
    log_request(Trace(question="q", answer=None, stop="blocked"), trace_id="blocked")
    log_request(
        Trace(question="q", answer="I don't know.", stop="answer"),
        trace_id="abstain",
    )
    log_request(Trace(question="q", answer=None, stop="abstain"), trace_id="stop-abstain")
    after = metrics_snapshot()
    assert after["errors"]["guard_block"] == before["errors"]["guard_block"] + 1
    assert after["traffic"]["dont_know"] == before["traffic"]["dont_know"] + 2
    requests = after["traffic"]["requests"]
    assert requests == before["traffic"]["requests"] + 3
    assert after["traffic"]["dont_know_share"] == after["traffic"]["dont_know"] / requests