"""GET /sessions and DELETE /sessions/{id}. A bearer sees and removes only its own rows."""

import hashlib
import sqlite3

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply


class FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="answer", tokens_in=1, tokens_out=1)

    async def astream(self, messages, specs):
        reply = await self.achat(messages, specs)
        if reply.content:
            yield reply.content
        yield reply


def _app(tmp_path, monkeypatch, name: str):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    db = tmp_path / name
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(db),
        }
    )
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    return app, db


def test_owner_lists_and_deletes_only_its_sessions(tmp_path, monkeypatch):
    app, db = _app(tmp_path, monkeypatch, "sessions.sqlite")
    caller_a = {"Authorization": "Bearer alpha"}
    caller_b = {"Authorization": "Bearer beta"}

    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["alpha", "beta"])
        assert client.get("/sessions").status_code == 401
        created = client.post("/sessions", headers=caller_a)
        assert created.status_code == 200
        session_id = created.json()["session_id"]
        asked = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "owned question"},
            headers=caller_a,
        )
        assert asked.status_code == 200
        assert asked.headers["content-type"].startswith("text/event-stream")
        listed_b = client.get("/sessions", headers=caller_b)
        assert listed_b.status_code == 200
        assert listed_b.json() == {"sessions": []}
        denied = client.delete(f"/sessions/{session_id}", headers=caller_b)
        assert denied.status_code == 404
        assert denied.json()["error"] == "unknown session"
        stolen = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "from b"},
            headers=caller_b,
        )
        assert stolen.status_code == 404
        assert stolen.json()["error"] == "unknown session"
        stored = app.state.session_store.load(session_id)
        assert [(role, content) for role, content, _at in stored or []] == [
            ("user", "owned question"),
            ("assistant", "answer"),
        ]
        listed_a = client.get("/sessions", headers=caller_a)
        assert listed_a.status_code == 200
        payload = listed_a.json()
        assert payload["sessions"][0]["session_id"] == session_id
        assert payload["sessions"][0]["name"] == "owned question"
        with sqlite3.connect(db) as conn:
            stored = conn.execute(
                "SELECT owner FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        assert stored[0] == hashlib.sha256(b"alpha").hexdigest()
        removed = client.delete(f"/sessions/{session_id}", headers=caller_a)
        assert removed.status_code == 200
        assert client.get("/sessions", headers=caller_a).json() == {"sessions": []}
        missing = client.delete("/sessions/missing", headers=caller_a)
        assert missing.status_code == 404
        gone = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "after delete"},
            headers=caller_a,
        )
        assert gone.status_code == 404
        assert gone.json()["error"] == "unknown session"
        with sqlite3.connect(db) as conn:
            left = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        assert left[0] == 0


def test_legacy_row_without_owner_stays_hidden(tmp_path, monkeypatch):
    db = tmp_path / "legacy.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO sessions (id) VALUES ('legacy')")
        conn.execute(
            """
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO messages (session_id, role, content) VALUES ('legacy', 'user', 'secret note')"
        )
    app, _db = _app(tmp_path, monkeypatch, "legacy.sqlite")
    caller_a = {"Authorization": "Bearer alpha"}

    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["alpha"])
        listed = client.get("/sessions", headers=caller_a)
        assert listed.status_code == 200
        assert listed.json() == {"sessions": []}
        assert "secret note" not in listed.text
        denied = client.delete("/sessions/legacy", headers=caller_a)
        assert denied.status_code == 404
        hidden = client.post(
            "/sessions/legacy/ask",
            json={"question": "hi"},
            headers=caller_a,
        )
        assert hidden.status_code == 404
    with sqlite3.connect(db) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(sessions)")]
        note = conn.execute(
            "SELECT content FROM messages WHERE session_id = 'legacy'"
        ).fetchone()
    assert "owner" in columns
    assert note[0] == "secret note"
