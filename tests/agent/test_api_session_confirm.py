"""A confirm pause is stored, and the next ask on that session can read it."""

import asyncio
import json

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply, ToolCall

_OFFER = {
    "property": "1028 Johnson Street",
    "price": 900000,
    "terms": "all cash",
}


class PausingLLM:
    def __init__(self, call: ToolCall) -> None:
        self.call = call
        self.seen: list[list[tuple[str, str]]] = []
        self._paused = False

    async def achat(self, messages, specs) -> LlmReply:
        self.seen.append([(message.role, message.content) for message in messages])
        if not self._paused:
            self._paused = True
            return LlmReply(content=None, tool_calls=[self.call], tokens_in=1, tokens_out=1)
        return LlmReply(content="noted", tokens_in=1, tokens_out=1)


def test_confirm_turn_is_visible_on_the_next_ask(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    ledger = tmp_path / "offers.jsonl"
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "AGENT_OFFERS_LEDGER": str(ledger),
            "TICKETS_PATH": str(tmp_path / "tickets.jsonl"),
        }
    )
    call = ToolCall(id="c1", name="submit_offer", arguments=json.dumps(_OFFER))
    fake = PausingLLM(call)
    app.dependency_overrides[get_llm] = lambda: fake
    headers = {"Authorization": "Bearer secret"}

    with TestClient(app) as client:
        asyncio.run(load_keys(app.state.redis, ["secret"]))
        missing = client.post("/sessions/missing/ask", json={"question": "hi"}, headers=headers)
        assert missing.status_code == 404
        created = client.post("/sessions", headers=headers)
        session_id = created.json()["session_id"]
        first = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "Please submit the offer."},
            headers=headers,
        )
        assert first.status_code == 200
        assert not ledger.exists()
        assert not (tmp_path / "tickets.jsonl").exists()
        second = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "What is waiting?"},
            headers=headers,
        )
        assert second.status_code == 200
        assert not ledger.exists()
        stateless = client.post("/ask", json={"question": "stateless only"}, headers=headers)
        assert stateless.status_code == 200

    follow = next(turn for turn in fake.seen if any(content == "What is waiting?" for _role, content in turn))
    contents = [content for _role, content in follow]
    assert "Please submit the offer." in contents
    assert any("1028 Johnson Street" in content and "waiting for confirmation" in content.lower() for content in contents)
    assert any("submit_offer" in content and "all cash" in content for content in contents)
    stored = app.state.session_store.load(session_id)
    stored_text = [content for _role, content in stored]
    assert "Please submit the offer." in stored_text
    assert any("1028 Johnson Street" in content for content in stored_text)
    assert "stateless only" not in stored_text
