"""The gateway masks the question before the loop and before the request log."""

import asyncio
import logging

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.adapters.structured_log import log_request
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply

_EMAIL = "ada.lovelace@example.com"


class _FakeLLM:
    def __init__(self) -> None:
        self.messages = []

    async def achat(self, messages, specs) -> LlmReply:
        self.messages = list(messages)
        return LlmReply(content="Noted.", tokens_in=1, tokens_out=1)


def test_ask_masks_email_before_the_model_and_the_log(monkeypatch, caplog):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    seen = []

    def capture(trace, *, trace_id, **kwargs):
        seen.append(trace)
        log_request(trace, trace_id=trace_id, **kwargs)

    monkeypatch.setattr("src.agent.app.http.endpoints.ask.log_request", capture)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "60",
            "API_RATE_WINDOW_SECONDS": "60",
        }
    )
    fake = _FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    with TestClient(app) as client:
        asyncio.run(load_keys(app.state.redis, ["secret"]))
        with caplog.at_level(logging.INFO, logger="agent.request"):
            response = client.post(
                "/ask",
                json={"question": f"Email {_EMAIL} about the rent."},
                headers={"Authorization": "Bearer secret"},
            )
    assert response.status_code == 200
    asked = " ".join(message.content for message in fake.messages if message.content)
    assert _EMAIL not in asked
    assert seen and _EMAIL not in (seen[0].question or "")
    assert caplog.records
    assert _EMAIL not in caplog.records[-1].message
