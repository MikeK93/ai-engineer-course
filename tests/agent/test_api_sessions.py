"""POST /sessions and POST /sessions/{id}/ask. History stays in SQLite for that id."""

import asyncio
import json

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply


class FakeLLM:
    def __init__(self) -> None:
        self.seen: list[list[tuple[str, str]]] = []

    async def achat(self, messages, specs) -> LlmReply:
        self.seen.append([(message.role, message.content) for message in messages])
        return LlmReply(content=f"answer {len(self.seen)}", tokens_in=1, tokens_out=1)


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


def _streamed_answer(response) -> str:
    """Done payload after more than one token event. Playback of a finished answer."""
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    kinds = [kind for kind, _payload in events]
    done_at = kinds.index("done")
    tokens = [payload["text"] for kind, payload in events[:done_at] if kind == "token"]
    assert len(tokens) > 1
    done = events[done_at][1]
    assert done["stop"] == "answer"
    assert "".join(tokens) == done["answer"]
    return done["answer"]


def test_second_ask_sees_the_same_session(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        }
    )
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    headers = {"Authorization": "Bearer secret"}

    with TestClient(app) as client:
        asyncio.run(load_keys(app.state.redis, ["secret"]))
        missing = client.post("/sessions/missing/ask", json={"question": "hi"}, headers=headers)
        assert missing.status_code == 404
        assert missing.json()["error"] == "unknown session"
        created = client.post("/sessions", headers=headers)
        assert created.status_code == 200
        session_id = created.json()["session_id"]
        first = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "first question"},
            headers=headers,
        )
        assert _streamed_answer(first) == "answer 1"
        second = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "second question"},
            headers=headers,
        )
        assert _streamed_answer(second) == "answer 2"
        contents = [content for _role, content in fake.seen[1]]
        assert "first question" in contents
        assert "answer 1" in contents
        after = app.state.session_store.load(session_id)
        assert [content for _role, content in after] == [
            "first question",
            "answer 1",
            "second question",
            "answer 2",
        ]
        stateless = client.post("/ask", json={"question": "stateless only"}, headers=headers)
        assert stateless.status_code == 200
        assert app.state.session_store.load(session_id) == after
        stateless_contents = [content for _role, content in fake.seen[2]]
        assert "first question" not in stateless_contents
        other = client.post("/sessions", headers=headers).json()["session_id"]
        client.post(f"/sessions/{other}/ask", json={"question": "other question"}, headers=headers)
        other_contents = [content for _role, content in fake.seen[-1]]
        assert "first question" not in other_contents
        assert "other question" in other_contents
