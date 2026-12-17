"""One listing thread per investor. A waiting card survives a new process."""

import asyncio
import json
import sqlite3

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash
from src.agent.adapters.mcp_client import McpArgs, McpResult
from src.agent.adapters.session_store import SessionStore
from src.agent.app.api import create_app, get_llm
from src.agent.core.listing_context import listing_context
from src.agent.domain.listing import Listing
from src.agent.domain.types import LlmReply, ToolCall, ToolOutcome
from src.agent.tools.registry import ToolSpec
from tests.agent.investor_session import attach_investor

_OFFER = {"property": "12 King Street", "price": 900000, "terms": "all cash"}
_OTHER = {"property": "12 King Street", "price": 800000, "terms": "loan"}


def test_open_ask_is_one_id_per_owner(tmp_path):
    store = SessionStore(tmp_path / "sessions.sqlite")
    first = store.open_ask("hash-a")
    assert store.open_ask("hash-a") == first
    assert store.open_ask("hash-b") != first
    assert store.ask_session("hash-a") == first
    assert store.ask_session("hash-c") is None
    assert store.create("hash-a") != first
    assert store.ask_session("hash-a") == first


def test_repeat_open_is_one_id_and_a_second_listing_or_investor_is_not(tmp_path):
    store = SessionStore(tmp_path / "sessions.sqlite")
    first = store.open_listing("hash-a", "lst-1")
    assert store.open_listing("hash-a", "lst-1") == first
    assert store.open_listing("hash-a", "lst-2") != first
    assert store.open_listing("hash-b", "lst-1") != first


def test_http_open_keeps_the_key_hash_as_owner(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    db = tmp_path / "sessions.sqlite"
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(db),
            "USER_DB": str(tmp_path / "users.sqlite"),
        }
    )
    with TestClient(app) as client:
        user_id = attach_investor(app, client)
        opened = client.post("/listings/lst-1/thread")
        assert opened.status_code == 200
        session_id = opened.json()["session_id"]
        again = client.post("/listings/lst-1/thread")
        assert again.json()["session_id"] == session_id
        other = client.post("/listings/lst-2/thread")
        assert other.json()["session_id"] != session_id
    with sqlite3.connect(db) as conn:
        owner = conn.execute(
            "SELECT owner FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
    assert owner[0] == key_hash(user_id)


class _Proposer:
    """First calls propose a write. Later calls answer in text."""

    def __init__(self, name: str, args: dict) -> None:
        self.name = name
        self.args = args
        self.answer = False

    async def astream(self, messages, specs):
        if self.answer:
            yield "The price is 2."
            yield LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)
            return
        yield LlmReply(
            content=None,
            tool_calls=[
                ToolCall(id="c1", name=self.name, arguments=json.dumps(self.args))
            ],
            tokens_in=1,
            tokens_out=1,
        )

    async def achat(self, messages, specs):
        raise AssertionError("listing stream uses astream")


def test_waiting_card_survives_a_new_process_and_does_not_block_the_next_turn(
    tmp_path, monkeypatch
):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    db = tmp_path / "sessions.sqlite"
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(db),
            "USER_DB": str(tmp_path / "users.sqlite"),
            "AGENT_OFFERS_LEDGER": str(tmp_path / "offers.jsonl"),
            "TICKETS_PATH": str(tmp_path / "tickets.jsonl"),
        }
    )
    fake = _Proposer("submit_offer", dict(_OFFER))
    app.dependency_overrides[get_llm] = lambda: fake
    with TestClient(app) as client:
        user_id = attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        proposed = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "Please submit an offer."},
        )
        assert proposed.status_code == 200
        assert "submit_offer" not in proposed.text
        assert "all cash" not in proposed.text
        owner = key_hash(user_id)
        assert SessionStore(db).card(session_id, owner) == ("submit_offer", _OFFER)
        fake.args = dict(_OTHER)
        again = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "Submit a different offer."},
        )
        assert again.status_code == 200
        assert SessionStore(db).card(session_id, owner) == ("submit_offer", _OFFER)
        fake.answer = True
        follow = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "What is the price?"},
        )
        assert follow.status_code == 200
        assert "session busy" not in follow.text
    reopened = SessionStore(db)
    assert reopened.card(session_id, owner) == ("submit_offer", _OFFER)
    assert not (tmp_path / "offers.jsonl").exists()


class _SlowSearch:
    """Blocks one beat so tool progress is visible, the same way the ask stream does."""

    def function_specs(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "search_corpus",
                    "description": "search",
                    "parameters": {"type": "object", "properties": {"query": {"type": "string"}}},
                },
            }
        ]

    def set_evidence_models(self, models) -> None:
        return None

    def tool_specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="search_corpus",
                args_model=McpArgs,
                tool_result=McpResult,
                safe=True,
                side_effect=False,
                untrusted=True,
            )
        ]

    async def acall(self, name, args, deadline):
        await asyncio.sleep(0)
        return ToolOutcome(text="secret-result", status="ok")

    def close(self) -> None:
        return None


class _Drafting:
    def __init__(self) -> None:
        self.calls = 0

    async def astream(self, messages, specs):
        self.calls += 1
        if self.calls == 1:
            yield "The "
            yield LlmReply(
                content=None,
                tool_calls=[
                    ToolCall(id="s1", name="search_corpus", arguments='{"query":"secret-arg"}')
                ],
                tokens_in=1,
                tokens_out=1,
            )
            return
        yield "price is 2."
        yield LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)

    async def achat(self, messages, specs):
        raise AssertionError("listing stream uses astream")


def test_listing_stream_rejects_confirm_and_still_emits_drafts(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "USER_DB": str(tmp_path / "users.sqlite"),
        }
    )
    fake = _Drafting()
    app.dependency_overrides[get_llm] = lambda: fake
    with TestClient(app) as client:
        attach_investor(app, client)
        app.state.mcp = _SlowSearch()
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        for autonomy in ("confirm", "auto"):
            denied = client.post(
                f"/sessions/{session_id}/ask",
                json={"question": "What is the price?", "autonomy": autonomy},
            )
            assert denied.status_code == 422
            assert not denied.headers["content-type"].startswith("text/event-stream")
        assert fake.calls == 0
        streamed = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "What is the price?"},
        )
    assert streamed.status_code == 200
    assert "event: draft_delta" in streamed.text
    assert "event: tool_start" in streamed.text
    assert "secret-arg" not in streamed.text
    assert "secret-result" not in streamed.text


class _ReadsListing:
    def __init__(self) -> None:
        self.system = ""

    async def astream(self, messages, specs):
        self.system = "\n".join(
            message.content for message in messages if message.role == "system"
        )
        yield LlmReply(content="The card price is empty.", tokens_in=1, tokens_out=1)

    async def achat(self, messages, specs):
        raise AssertionError("listing stream uses astream")


def test_listing_thread_puts_the_card_in_front_of_the_question(tmp_path, monkeypatch):
    row = Listing(
        id="lst-vic",
        broker_id="bea",
        address="PO Box 39009",
        city="Victoria",
        price=None,
        total_price=20_000,
        name="Super cool listing",
        source_id="src-1",
        published=True,
    )
    note = listing_context(row)
    assert "Price: empty" in note
    assert "Total price: 20000" in note
    assert 'Set property to "Super cool listing"' in note
    unnamed = row.model_copy(update={"name": None})
    assert 'Set property to "PO Box 39009"' in listing_context(unnamed)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "USER_DB": str(tmp_path / "users.sqlite"),
            "LISTING_DB": str(tmp_path / "listings.sqlite"),
        }
    )
    fake = _ReadsListing()
    app.dependency_overrides[get_llm] = lambda: fake
    with TestClient(app) as client:
        attach_investor(app, client)
        app.state.listing_store.save_listing(row)
        session_id = client.post("/listings/lst-vic/thread").json()["session_id"]
        asked = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "What's the price?"},
        )
    assert asked.status_code == 200
    assert "PO Box 39009" in fake.system
    assert "Price: empty" in fake.system
    assert "Total price: 20000.0" in fake.system or "Total price: 20000" in fake.system
    assert "Super cool listing" in fake.system
    assert 'Set property to "Super cool listing"' in fake.system
    assert "keep the card value" in fake.system
