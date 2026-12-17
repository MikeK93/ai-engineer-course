"""Allow confirms a stored card through the guard. Deny writes nothing."""

import asyncio
import sys
import threading
import time
from pathlib import Path

import fakeredis
import httpx
import pytest
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash
from src.agent.adapters.mcp_client import McpTools
from src.agent.adapters.sent_store import SqliteSentStore
from src.agent.adapters.session_store import SessionStore
from src.agent.app.api import create_app, get_llm
from src.agent.core.confirm_card import confirm_reply
from src.agent.core.executor import Executor
from src.agent.core.guard import Guard
from src.agent.core.loop import AgentLoop
from src.agent.domain.sent import Sent
from src.agent.domain.types import LlmReply, ToolOutcome
from tests.agent.investor_session import attach_investor
from tests.agent.memory_sent_store import MemorySentStore

_OFFER = {"property": "12 King Street", "price": 900000, "terms": "all cash"}
_SUNNY = {
    "property": "Sunnybrook Business Park",
    "price": 500000,
    "terms": "no other terms",
}
_DETAILS = {"title": "Roof report", "body": "Please send the inspection"}
_OFFER_SENT = "Submitted the offer for 12 King Street at 900000, terms all cash."
_SUNNY_SENT = (
    "Submitted the offer for Sunnybrook Business Park at 500000, terms no other terms."
)
_SUNNY_DENIED = (
    "The offer for Sunnybrook Business Park at 500000, terms no other terms, was not sent."
)
_DETAILS_SENT = "Sent the request for more details: Roof report. Please send the inspection."
_DETAILS_DENIED = (
    "The request for more details was not sent: Roof report. Please send the inspection."
)


def _answer_on_another_thread(confirm) -> bool:
    box: list[bool] = []

    def run() -> None:
        box.append(bool(confirm("Confirm?")))

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    return box[0]


class _Quiet:
    async def astream(self, messages, specs):
        yield "Noted."
        yield LlmReply(content="Noted.", tokens_in=1, tokens_out=1)

    async def achat(self, messages, specs):
        raise AssertionError("stream path")


class _Mcp:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.confirm = None

    def set_confirm(self, confirm) -> None:
        self.confirm = confirm

    async def acall(self, name, args, deadline):
        # The real MCP client elicits on its own thread. A context-local flag is invisible there.
        answer = False if self.confirm is None else _answer_on_another_thread(self.confirm)
        self.calls.append((name, dict(args), answer))
        if not answer:
            return ToolOutcome(text="ERROR: confirmation declined", status="error")
        return ToolOutcome(text="created", status="ok")

    def close(self) -> None:
        return None


def _app(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "USER_DB": str(tmp_path / "users.sqlite"),
            "SENT_DB": str(tmp_path / "sent.sqlite"),
            "AGENT_OFFERS_LEDGER": str(tmp_path / "offers.jsonl"),
            "TICKETS_PATH": str(tmp_path / "tickets.jsonl"),
        }
    )
    app.dependency_overrides[get_llm] = lambda: _Quiet()
    return app


def _card(app, client, session_id: str, user_id: str) -> str:
    owner = key_hash(user_id)
    app.state.session_store.keep_card(session_id, owner, "submit_offer", dict(_OFFER))
    return owner


def _forbid_side_paths(monkeypatch) -> None:
    def boom(*_args, **_kwargs):
        raise AssertionError("side path")

    monkeypatch.setattr(Executor, "perform", boom)
    monkeypatch.setattr(Executor, "aperform", boom)
    monkeypatch.setattr(AgentLoop, "resume", boom)
    monkeypatch.setattr(AgentLoop, "aresume", boom)
    monkeypatch.setattr("builtins.input", boom)


@pytest.mark.parametrize("body", [{}, {"close": True}, {"allow": False}])
def test_empty_close_and_deny_clear_the_card_without_a_tool(tmp_path, monkeypatch, body):
    app = _app(tmp_path, monkeypatch)
    mcp = _Mcp()
    with TestClient(app) as client:
        app.state.mcp = mcp
        user_id = attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        owner = _card(app, client, session_id, user_id)
        denied = client.post(f"/sessions/{session_id}/confirm", json=body)
        assert denied.status_code == 200
        assert denied.json()["allow"] is False
        assert mcp.calls == []
        assert mcp.confirm is not None
        assert mcp.confirm("Confirm?") is False
        assert app.state.session_store.card(session_id, owner) is None
        assert app.state.sent_store.for_listing("lst-1") == []
        assert not (tmp_path / "offers.jsonl").exists()
        assert not (tmp_path / "tickets.jsonl").exists()
        turns = app.state.session_store.load(session_id, owner)
        if body.get("close"):
            assert turns == []
        else:
            assert turns == [
                (
                    "assistant",
                    "The offer for 12 King Street at 900000, terms all cash, was not sent.",
                    turns[0][2],
                )
            ]
            assert app.state.session_store.message_tools(session_id) == [[]]


def test_leaving_and_a_sentence_do_not_allow(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    db = tmp_path / "sessions.sqlite"
    with TestClient(app) as client:
        user_id = attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        owner = _card(app, client, session_id, user_id)
        asked = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "Yes, I allow the offer."},
        )
        assert asked.status_code == 200
        assert app.state.sent_store.for_listing("lst-1") == []
    assert SessionStore(db).card(session_id, owner) == ("submit_offer", _OFFER)


def test_allow_calls_guard_decide_and_stores_one_row(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    mcp = _Mcp()
    seen: list[str] = []
    original = Guard.decide

    def spy(self, name):
        seen.append(name)
        return original(self, name)

    monkeypatch.setattr(Guard, "decide", spy)
    _forbid_side_paths(monkeypatch)
    with TestClient(app) as client:
        app.state.mcp = mcp
        user_id = attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        owner = _card(app, client, session_id, user_id)
        allowed = client.post(f"/sessions/{session_id}/confirm", json={"allow": True})
        assert allowed.status_code == 200
        assert allowed.json()["allow"] is True
        assert seen == ["submit_offer"]
        assert mcp.calls == [("submit_offer", _OFFER, True)]
        rows = app.state.sent_store.for_listing("lst-1")
        assert len(rows) == 1
        assert rows[0].listing_id == "lst-1"
        assert rows[0].tool == "submit_offer"
        assert rows[0].arguments == _OFFER
        assert app.state.session_store.card(session_id, owner) is None
        loaded = client.get(f"/sessions/{session_id}/messages").json()["messages"]
        assert loaded[-1]["content"] == _OFFER_SENT
        assert loaded[-1]["tools"] == [
            {"name": "submit_offer", "status": "ok", "at": loaded[-1]["at"]}
        ]
        assert client.post("/listings/lst-1/sent/reply", json={}).status_code == 404
        assert client.post("/listings/lst-1/sent/close", json={}).status_code == 404
        assert len(app.state.sent_store.for_listing("lst-1")) == 1
    assert not (tmp_path / "offers.jsonl").exists()


def test_sent_row_survives_a_new_process(tmp_path):
    row = Sent(listing_id="lst-1", tool="submit_offer", arguments=dict(_OFFER))
    memory = MemorySentStore()
    memory.append(row)
    assert memory.for_listing("lst-1") == [row]
    path = tmp_path / "sent.sqlite"
    SqliteSentStore(path).append(row)
    assert SqliteSentStore(path).for_listing("lst-1") == [row]


def test_guard_refuse_runs_no_tool_and_writes_no_row(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    mcp = _Mcp()
    monkeypatch.setattr(Guard, "decide", lambda self, name: "refuse")
    with TestClient(app) as client:
        app.state.mcp = mcp
        user_id = attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        owner = _card(app, client, session_id, user_id)
        refused = client.post(f"/sessions/{session_id}/confirm", json={"allow": True})
        assert refused.status_code == 200
        assert refused.json()["allow"] is False
        assert mcp.calls == []
        assert app.state.sent_store.for_listing("lst-1") == []
        assert app.state.session_store.card(session_id, owner) is None
        turns = app.state.session_store.load(session_id, owner)
        assert turns[-1][1] == (
            "The offer for 12 King Street at 900000, terms all cash, was not sent."
        )
        assert app.state.session_store.message_tools(session_id) == [[]]


class _Clock:
    def now(self) -> float:
        return time.monotonic()


def test_allow_is_confirm_write_on_the_server(tmp_path, monkeypatch):
    """The server accepts the callback. It does not auto-approve, and Deny never calls it."""
    root = Path(__file__).resolve().parents[2]
    ledger = tmp_path / "server-ledger.jsonl"
    client = McpTools(
        [sys.executable, "-m", "tests.corpus_mcp.fake_server"],
        cwd=root,
        env={
            "PYTHONPATH": str(root),
            "ENABLE_WRITE_TOOLS": "1",
            "ROLE": "writer",
            "CORPUS_LEDGER": str(ledger),
            "CORPUS_AUDIT": str(tmp_path / "audit.jsonl"),
        },
        clock=_Clock(),
        confirm=None,
    )
    client.start()
    try:
        app = _app(tmp_path, monkeypatch)
        with TestClient(app) as http:
            app.state.mcp = client
            user_id = attach_investor(app, http)
            session_id = http.post("/listings/lst-1/thread").json()["session_id"]
            _card(app, http, session_id, user_id)
            denied = http.post(f"/sessions/{session_id}/confirm", json={})
            assert denied.status_code == 200
            assert denied.json()["allow"] is False
            assert not ledger.exists()
            assert app.state.sent_store.for_listing("lst-1") == []
            _card(app, http, session_id, user_id)
            allowed = http.post(f"/sessions/{session_id}/confirm", json={"allow": True})
            assert allowed.status_code == 200, allowed.text
            assert allowed.json()["allow"] is True
            assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1
            assert len(app.state.sent_store.for_listing("lst-1")) == 1
    finally:
        client.close()


class _HoldMcp:
    """Blocks inside the tool call so a second Allow can arrive while it runs."""

    def __init__(self) -> None:
        self.confirm = None
        self.calls: list[tuple] = []
        self.cards: list = []
        self.look = None
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    def set_confirm(self, confirm) -> None:
        self.confirm = confirm

    async def acall(self, name, args, deadline):
        self.calls.append(name)
        self.cards.append(None if self.look is None else self.look())
        if len(self.calls) > 1:
            return ToolOutcome(text="created", status="ok")
        self.entered.set()
        await self.release.wait()
        return ToolOutcome(text="created", status="ok")

    def close(self) -> None:
        return None


class _FailMcp:
    def __init__(self) -> None:
        self.confirm = None

    def set_confirm(self, confirm) -> None:
        self.confirm = confirm

    async def acall(self, name, args, deadline):
        return ToolOutcome(text="ERROR: declined", status="error")

    def close(self) -> None:
        return None


def test_overlapping_allows_store_one_row(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    mcp = _HoldMcp()

    async def body():
        async with app.router.lifespan_context(app):
            app.state.mcp = mcp
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                user_id = attach_investor(app, client)
                session_id = (await client.post("/listings/lst-1/thread")).json()["session_id"]
                owner = _card(app, client, session_id, user_id)
                mcp.look = lambda: app.state.session_store.card(session_id, owner)
                first_task = asyncio.create_task(
                    client.post(f"/sessions/{session_id}/confirm", json={"allow": True})
                )
                await asyncio.wait_for(mcp.entered.wait(), timeout=5)
                second = await client.post(
                    f"/sessions/{session_id}/confirm", json={"allow": True}
                )
                mcp.release.set()
                first = await first_task
        return first, second

    first, second = asyncio.run(body())
    statuses = sorted([first.status_code, second.status_code])
    assert statuses == [200, 409]
    assert second.status_code == 409
    assert second.json()["error"] == "no card"
    assert len(app.state.sent_store.for_listing("lst-1")) == 1
    assert mcp.calls == ["submit_offer"]
    assert mcp.cards == [None]


class _SearchOnlyMcp:
    """Corpus server that does not list write tools. Calling one returns the live error."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.confirm = None

    def tool_specs(self):
        return [type("Spec", (), {"name": "search_corpus"})()]

    def set_confirm(self, confirm) -> None:
        self.confirm = confirm

    async def acall(self, name, args, deadline):
        self.calls.append(name)
        return ToolOutcome(text=f"ERROR: Unknown tool: {name}", status="error")

    def close(self) -> None:
        return None


def test_allow_runs_a_local_offer_when_the_server_does_not_list_it(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    mcp = _SearchOnlyMcp()
    _forbid_side_paths(monkeypatch)
    with TestClient(app) as client:
        app.state.mcp = mcp
        user_id = attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        owner = _card(app, client, session_id, user_id)
        allowed = client.post(f"/sessions/{session_id}/confirm", json={"allow": True})
        assert allowed.status_code == 200
        assert allowed.json()["allow"] is True
        assert mcp.calls == []
        rows = app.state.sent_store.for_listing("lst-1")
        assert len(rows) == 1
        assert rows[0].arguments == _OFFER
        assert app.state.session_store.card(session_id, owner) is None
        loaded = client.get(f"/sessions/{session_id}/messages").json()["messages"]
        assert loaded[-1]["content"] == _OFFER_SENT
        assert loaded[-1]["tools"] == [
            {"name": "submit_offer", "status": "ok", "at": loaded[-1]["at"]}
        ]
    ledger = (tmp_path / "offers.jsonl").read_text(encoding="utf-8")
    assert "12 King Street" in ledger
    assert session_id in ledger


def test_failed_tool_restores_the_card_only_when_no_sent_row(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    mcp = _FailMcp()
    with TestClient(app) as client:
        app.state.mcp = mcp
        user_id = attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        owner = _card(app, client, session_id, user_id)
        failed = client.post(f"/sessions/{session_id}/confirm", json={"allow": True})
        assert failed.status_code == 502
        assert "declined" in failed.json()["error"]
        assert app.state.sent_store.for_listing("lst-1") == []
        assert app.state.session_store.card(session_id, owner) == ("submit_offer", _OFFER)
        assert app.state.session_store.load(session_id, owner) == []

    seeded = _app(tmp_path / "seeded", monkeypatch)
    seeded.state.sent_store.append(
        Sent(listing_id="lst-1", tool="submit_offer", arguments=dict(_OFFER))
    )
    with TestClient(seeded) as client:
        seeded.state.mcp = _FailMcp()
        user_id = attach_investor(seeded, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        owner = _card(seeded, client, session_id, user_id)
        failed = client.post(f"/sessions/{session_id}/confirm", json={"allow": True})
        assert failed.status_code == 502
        assert "declined" in failed.json()["error"]
        assert len(seeded.state.sent_store.for_listing("lst-1")) == 1
        assert seeded.state.session_store.card(session_id, owner) is None
        assert seeded.state.session_store.load(session_id, owner) == []


def test_confirm_reply_names_only_the_fields_on_the_card():
    sunny = dict(_SUNNY)
    assert confirm_reply("submit_offer", sunny, sent=True) == _SUNNY_SENT
    assert confirm_reply("submit_offer", sunny, sent=False) == _SUNNY_DENIED
    assert confirm_reply("request_more_details", dict(_DETAILS), sent=True) == _DETAILS_SENT
    assert confirm_reply("request_more_details", dict(_DETAILS), sent=False) == _DETAILS_DENIED
    assert confirm_reply(
        "submit_offer",
        {"property": "Sunnybrook Business Park", "price": 500000},
        sent=True,
    ) == "Submitted the offer for Sunnybrook Business Park at 500000."
    assert confirm_reply("request_more_details", {"title": "Roof report"}, sent=True) == (
        "Sent the request for more details: Roof report."
    )
    extra = confirm_reply(
        "request_more_details",
        {
            "title": "Roof report",
            "body": "Please send the inspection",
            "property": "Sunnybrook Business Park",
        },
        sent=True,
    )
    assert extra == (
        "Sent the request for more details: Roof report. Please send the inspection. "
        "property Sunnybrook Business Park."
    )
    assert "price" not in extra
    assert confirm_reply(
        "submit_offer",
        {"price": 500000.0, "terms": "no other terms"},
        sent=False,
    ) == "The offer at 500000, terms no other terms, was not sent."


def test_confirm_persists_offer_and_details_turns(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    mcp = _SearchOnlyMcp()
    with TestClient(app) as client:
        app.state.mcp = mcp
        user_id = attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        owner = key_hash(user_id)
        store = app.state.session_store

        store.keep_card(session_id, owner, "submit_offer", dict(_SUNNY))
        allowed = client.post(f"/sessions/{session_id}/confirm", json={"allow": True})
        assert allowed.status_code == 200, allowed.text
        offer = client.get(f"/sessions/{session_id}/messages").json()["messages"][-1]
        assert offer["role"] == "assistant"
        assert offer["content"] == _SUNNY_SENT
        assert offer["tools"] == [{"name": "submit_offer", "status": "ok", "at": offer["at"]}]

        store.keep_card(session_id, owner, "request_more_details", dict(_DETAILS))
        details_allowed = client.post(
            f"/sessions/{session_id}/confirm", json={"allow": True}
        )
        assert details_allowed.status_code == 200, details_allowed.text
        details = client.get(f"/sessions/{session_id}/messages").json()["messages"][-1]
        assert details["content"] == _DETAILS_SENT
        assert details["tools"] == [
            {"name": "request_more_details", "status": "ok", "at": details["at"]}
        ]

        again = client.get(f"/sessions/{session_id}/messages").json()["messages"]
        assert [row["content"] for row in again[-2:]] == [_SUNNY_SENT, _DETAILS_SENT]

        store.keep_card(session_id, owner, "submit_offer", dict(_SUNNY))
        denied = client.post(f"/sessions/{session_id}/confirm", json={"allow": False})
        assert denied.status_code == 200
        assert denied.json()["allow"] is False
        denied_offer = client.get(f"/sessions/{session_id}/messages").json()["messages"][-1]
        assert denied_offer["content"] == _SUNNY_DENIED
        assert "tools" not in denied_offer

        store.keep_card(session_id, owner, "request_more_details", dict(_DETAILS))
        denied_details = client.post(
            f"/sessions/{session_id}/confirm", json={"allow": False}
        )
        assert denied_details.json()["allow"] is False
        denied_row = client.get(f"/sessions/{session_id}/messages").json()["messages"][-1]
        assert denied_row["content"] == _DETAILS_DENIED
        assert "tools" not in denied_row

        before = client.get(f"/sessions/{session_id}/messages").json()
        store.keep_card(session_id, owner, "submit_offer", dict(_SUNNY))
        closed = client.post(f"/sessions/{session_id}/confirm", json={"close": True})
        assert closed.status_code == 200
        assert closed.json()["allow"] is False
        assert client.get(f"/sessions/{session_id}/messages").json() == before
        assert store.card(session_id, owner) is None

        store.keep_card(session_id, owner, "request_more_details", dict(_DETAILS))
        app.state.mcp = _FailMcp()
        failed = client.post(f"/sessions/{session_id}/confirm", json={"allow": True})
        assert failed.status_code == 502
        assert client.get(f"/sessions/{session_id}/messages").json() == before
    assert "Sunnybrook Business Park" in (tmp_path / "offers.jsonl").read_text(encoding="utf-8")
    assert "Roof report" in (tmp_path / "tickets.jsonl").read_text(encoding="utf-8")
