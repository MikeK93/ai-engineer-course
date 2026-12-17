"""Gateway maps LLM outage to 503 JSON or SSE error."""

import json
from datetime import datetime, timezone

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash, load_keys
from tests.agent.investor_session import attach_investor
from src.agent.adapters.llm_litellm import LlmUnavailable
from src.agent.app.api import create_app, get_llm
from src.agent.app.config import PRICE_IN, PRICE_OUT
from src.agent.app.http.utils.abort_cost import abort_usd
from src.agent.domain.types import LlmReply


class _OkLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="cached NOI", tokens_in=1, tokens_out=1)


class _FailLLM:
    async def achat(self, messages, specs) -> LlmReply:
        raise LlmUnavailable("provider secret down")

    async def astream(self, messages, specs):
        raise LlmUnavailable("provider secret down")
        yield ""


def _events(body: str) -> list[tuple[str, dict]]:
    found: list[tuple[str, dict]] = []
    kind = ""
    for line in body.splitlines():
        if line.startswith("event: "):
            kind = line.removeprefix("event: ")
        elif line.startswith("data: ") and kind:
            found.append((kind, json.loads(line.removeprefix("data: "))))
            kind = ""
    return found


def test_ask_returns_503_when_llm_unavailable(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(environ={"REDIS_URL": "redis://example/0", "API_KEY_BUDGET_USD": "10"})
    app.dependency_overrides[get_llm] = lambda: _FailLLM()
    headers = {"Authorization": "Bearer secret"}
    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
        response = client.post(
            "/ask",
            json={"question": "What is NOI?"},
            headers=headers,
        )
    assert response.status_code == 503
    assert response.json()["error"] == "llm unavailable"


def test_stream_returns_sse_error_on_llm_unavailable(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(environ={"REDIS_URL": "redis://example/0", "API_KEY_BUDGET_USD": "10"})
    app.dependency_overrides[get_llm] = lambda: _FailLLM()
    headers = {"Authorization": "Bearer secret"}
    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        user_id = attach_investor(app, client, digest=key_hash("secret"))
        response = client.post(
            "/ask/stream",
            json={"question": "What is NOI?"},
            headers=headers,
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = _events(response.text)
        assert events == [("error", {"stop": "unavailable", "answer": None})]
        assert "provider secret" not in response.text
        assert client.portal.call(redis.keys, "sresp:v1:*") == []
        assert client.portal.call(redis.keys, "ssem:v1:*") == []
        day = datetime.now(timezone.utc).date().isoformat()
        spent = float(client.portal.call(redis.get, f"budget:browser:{user_id}:{day}"))
        question = "What is NOI?"
        assert abs(spent - abort_usd(question, "", price_in=PRICE_IN, price_out=PRICE_OUT)) < 1e-12


def test_cached_answer_skips_llm_when_primary_would_fail(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    env = {"REDIS_URL": "redis://example/0", "API_KEY_BUDGET_USD": "10"}
    app = create_app(environ=env)
    llm = _OkLLM()
    app.dependency_overrides[get_llm] = lambda: llm
    question = "What is NOI?"
    headers = {"Authorization": "Bearer secret"}
    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
        warm = client.post("/ask", json={"question": question}, headers=headers)
        assert warm.status_code == 200
        app.dependency_overrides[get_llm] = lambda: _FailLLM()
        response = client.post("/ask", json={"question": question}, headers=headers)
    assert response.status_code == 200
    assert response.json()["answer"] == "cached NOI"