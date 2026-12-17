"""Key budget warning at 80% of the daily cap."""

import json
import logging
from datetime import datetime, timezone

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash, load_keys
from tests.agent.investor_session import attach_investor
from src.agent.adapters.key_budget import maybe_alert_key_budget
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply


def test_maybe_alert_emits_one_line_at_threshold(caplog):
    with caplog.at_level(logging.INFO, logger="agent.alert"):
        maybe_alert_key_budget(spent_usd=8.0, cap_usd=10.0, trace_id="t1")
        maybe_alert_key_budget(spent_usd=7.9, cap_usd=10.0, trace_id="t2")
    alerts = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "agent.alert"
    ]
    assert len(alerts) == 1
    assert alerts[0]["alert"] == "key_budget_warning"
    assert alerts[0]["trace_id"] == "t1"


class _FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="ok", tokens_in=1, tokens_out=1)


def test_ask_over_eighty_percent_budget_logs_warning(monkeypatch, caplog):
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
    digest = key_hash("secret")
    day = datetime.now(timezone.utc).date().isoformat()

    async def seed() -> None:
        await load_keys(redis, ["secret"])
        await redis.set(f"budget:{digest}:{day}", "8")

    with TestClient(app) as client:
        client.portal.call(seed)
        attach_investor(app, client, digest=digest)
        with caplog.at_level(logging.INFO, logger="agent.alert"):
            response = client.post(
                "/ask",
                json={"question": "What is NOI?"},
                headers=headers,
            )
    assert response.status_code == 200
    alerts = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "agent.alert"
    ]
    assert len(alerts) == 1
    assert alerts[0]["alert"] == "key_budget_warning"