"""One JSON log line per ask. The question text stays out of the line."""

import asyncio
import json
import logging

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.adapters.structured_log import log_request
from src.agent.app.api import create_app, get_llm
from src.agent.domain.trace import StepRecord, Trace
from src.agent.domain.types import LlmReply


def test_log_line_is_json_and_names_the_trace(caplog):
    trace = Trace(
        question="ada@example.com",
        answer="2",
        stop="answer",
        steps=[StepRecord(index=1, kind="model", name="llm", ms=3)],
        tokens_in=2,
        tokens_out=1,
        usd=0.01,
    )
    with caplog.at_level(logging.INFO, logger="agent.request"):
        log_request(trace, trace_id="trace-1")
    payload = json.loads(caplog.records[-1].message)
    assert payload["trace_id"] == "trace-1"
    assert payload["stop"] == "answer"
    assert payload["tokens"] == {"in": 2, "out": 1}
    assert payload["cost"] == 0.01
    assert payload["stages"] == [{"kind": "model", "name": "llm", "ms": 3}]
    assert "ada@example.com" not in caplog.records[-1].message


class _FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)


def test_ask_logs_a_parseable_trace_id(monkeypatch, caplog):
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
                "/v1/ask",
                json={"question": "What is the price?"},
                headers={"Authorization": "Bearer secret"},
            )
    assert response.status_code == 200
    payload = json.loads(caplog.records[-1].message)
    assert payload["trace_id"]
    assert "What is the price?" not in caplog.records[-1].message
