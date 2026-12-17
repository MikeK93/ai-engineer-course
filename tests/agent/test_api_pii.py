"""The gateway masks the question before the loop and before the request log."""

import logging
import os
from pathlib import Path

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash, load_keys
from tests.agent.investor_session import attach_investor
from src.agent.adapters.structured_log import log_request
from src.agent.app.api import create_app, get_llm
from src.agent.domain.trace import ToolCallRecord, Trace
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
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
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


_PHONE = "+380501234567"
_IPN = "1234567899"


def test_request_log_file_has_no_raw_email_phone_or_ipn(monkeypatch, tmp_path):
    """The file under GATEWAY_LOG_DIR is the body that was written, not the in-memory trace."""
    log_dir = tmp_path / "gateway"
    monkeypatch.setenv("GATEWAY_LOG_DIR", str(log_dir))
    trace = Trace(
        question=f"Email {_EMAIL} about the flat.",
        answer=f"Call {_PHONE} and quote ІПН {_IPN}.",
        stop="answer",
        tool_calls=[
            ToolCallRecord(
                step=1,
                name="search_corpus",
                args={"query": f"owner {_EMAIL}"},
                status="ok",
                ms=1,
                result=f"phone {_PHONE} ipn {_IPN}",
            )
        ],
    )
    log_request(trace, trace_id="pii-file")
    written = _request_log_text(Path(os.environ["GATEWAY_LOG_DIR"]))
    assert _EMAIL not in written
    assert _PHONE not in written
    assert _IPN not in written
    assert "[EMAIL]" in written
    assert "[PHONE]" in written
    assert "[IPN]" in written


def test_cached_answer_stores_masks_only(monkeypatch):
    """Redis holds the masked answer. The rest of the sentence stays."""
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
    app.dependency_overrides[get_llm] = lambda: _Answer(
        f"Email {_EMAIL}, call {_PHONE}, ІПН {_IPN}. Rent is due."
    )
    app.state.semantic_embed = lambda _text: [1.0, 0.0]
    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
        response = client.post(
            "/ask",
            json={"question": "What is the rent?"},
            headers={"Authorization": "Bearer secret"},
        )
        stored = client.portal.call(_redis_text, redis)
    assert response.status_code == 200
    assert _EMAIL not in stored
    assert _PHONE not in stored
    assert _IPN not in stored
    assert "Rent is due." in stored
    assert "[EMAIL]" in stored
    assert "[PHONE]" in stored
    assert "[IPN]" in stored


class _Answer:
    def __init__(self, content: str) -> None:
        self.content = content

    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content=self.content, tokens_in=1, tokens_out=1)


async def _redis_text(client) -> str:
    chunks: list[str] = []
    for key in await client.keys("*"):
        kind = await client.type(key)
        if kind == "string":
            chunks.append(await client.get(key) or "")
        elif kind == "list":
            chunks.extend(await client.lrange(key, 0, -1))
    return "\n".join(chunks)


def _request_log_text(directory: Path) -> str:
    matches = list(directory.glob("log_*.json"))
    assert len(matches) == 1
    assert not (directory / "requests.jsonl").exists()
    return matches[0].read_text(encoding="utf-8")
