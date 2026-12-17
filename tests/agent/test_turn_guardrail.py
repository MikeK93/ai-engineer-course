"""A masked listing-thread turn is one guardrail event on that session."""

import fakeredis
from fastapi.testclient import TestClient

from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply
from tests.agent.investor_session import attach_investor

_EMAIL = "ada.lovelace@example.com"
_PHONE = "+380501234567"
_IPN = "1234567899"
_QUESTION = f"Email {_EMAIL} or call {_PHONE} about ІПН {_IPN}."


class _Json:
    async def achat(self, messages, specs):
        return LlmReply(content="Noted.", tokens_in=1, tokens_out=1)

    async def astream(self, messages, specs):
        reply = await self.achat(messages, specs)
        if reply.content:
            yield reply.content
        yield reply


class _Answer:
    def __init__(self) -> None:
        self.calls = 0

    async def astream(self, messages, specs):
        self.calls += 1
        yield "Noted."
        yield LlmReply(content="Noted.", tokens_in=1, tokens_out=1)

    async def achat(self, messages, specs):
        raise AssertionError("listing stream uses astream")


def test_one_masked_turn_stores_one_event_on_that_thread(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    event_db = tmp_path / "events.sqlite"
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "USER_DB": str(tmp_path / "users.sqlite"),
            "EVENT_DB": str(event_db),
        }
    )
    app.dependency_overrides[get_llm] = lambda: _Answer()
    with TestClient(app) as client:
        attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        turned = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": _QUESTION},
        )
        assert turned.status_code == 200
    events = app.state.event_store.all()
    assert len(events) == 1
    event = events[0]
    assert event.session_id == session_id
    assert event.listing_id == "lst-1"
    assert event.kind
    assert event.outcome
    assert event.time is not None
    for secret in (_EMAIL, _PHONE, _IPN):
        assert secret not in event.question
    stored = event_db.read_bytes().decode("utf-8", errors="ignore")
    for secret in (_EMAIL, _PHONE, _IPN):
        assert secret not in stored


def test_ask_does_not_stamp_another_owners_session(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "USER_DB": str(tmp_path / "users.sqlite"),
            "EVENT_DB": str(tmp_path / "events.sqlite"),
        }
    )
    app.dependency_overrides[get_llm] = lambda: _Json()
    other = app.state.session_store.create("someone-else")
    with TestClient(app) as client:
        attach_investor(app, client)
        own = client.post("/sessions").json()["session_id"]
        stolen = client.post(
            "/ask",
            json={
                "question": f"Email {_EMAIL} about this listing.",
                "session": {"session_id": other},
            },
        )
        assert stolen.status_code == 200
        kept = client.post(
            "/ask",
            json={
                "question": f"Email {_EMAIL} about this listing.",
                "session": {"session_id": own},
            },
        )
        assert kept.status_code == 200
    events = app.state.event_store.all()
    assert [event.session_id for event in events] == [None, own]
    assert other not in {event.session_id for event in events}
