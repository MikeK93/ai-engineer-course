"""POST /ask/stream. Events are only token, done, and error."""

import asyncio
import json

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply


class FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def achat(self, messages, specs) -> LlmReply:
        self.calls += 1
        return LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)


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


def test_stream_events_are_token_then_done(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(environ={"REDIS_URL": "redis://example/0", "API_KEY_BUDGET_USD": "10"})
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    headers = {"Authorization": "Bearer secret"}

    with TestClient(app) as client:
        asyncio.run(load_keys(app.state.redis, ["secret"]))
        response = client.post(
            "/ask/stream",
            json={"question": "What is the price?"},
            headers=headers,
        )
    assert response.status_code == 200
    events = _events(response.text)
    kinds = [kind for kind, _payload in events]
    assert kinds
    assert set(kinds) <= {"token", "done", "error"}
    assert kinds[0] == "token"
    tokens = [payload["text"] for kind, payload in events if kind == "token"]
    done = [payload for kind, payload in events if kind == "done"]
    assert done
    assert done[-1]["stop"] == "answer"
    assert done[-1]["answer"]
    assert len(tokens) > 1
    assert "".join(tokens) == done[-1]["answer"]
    assert all(piece != done[-1]["answer"] for piece in tokens)
