"""Investor Sessions list: listing name and a waiting card, from the thread row."""

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.app.api import create_app
from src.agent.domain.listing import Listing
from src.agent.domain.session_title import session_title_from_question
from tests.agent.investor_session import attach_investor

_SECRET = "cookie-secret"


def _env(tmp_path) -> dict[str, str]:
    return {
        "REDIS_URL": "redis://example/0",
        "API_KEY_BUDGET_USD": "10",
        "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        "USER_DB": str(tmp_path / "users.sqlite"),
        "LISTING_DB": str(tmp_path / "listings.sqlite"),
        "ACCOUNT_COOKIE_SECRET": _SECRET,
    }


def _app(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    return create_app(environ=_env(tmp_path))


def _listing(listing_id: str, address: str) -> Listing:
    return Listing(
        id=listing_id,
        broker_id="broker-1",
        address=address,
        city="Kyiv",
        source_id="src-1",
        published=True,
    )


def test_ask_thread_is_one_named_session_without_a_listing(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        user_id = attach_investor(app, client)
        opened = client.post("/ask/thread")
        assert opened.status_code == 200
        session_id = opened.json()["session_id"]
        assert client.post("/ask/thread").json()["session_id"] == session_id
        plain_id = client.post("/sessions").json()["session_id"]
        listed = {row["session_id"]: row for row in client.get("/sessions").json()["sessions"]}
        assert listed[session_id]["session_id"] == session_id
        assert listed[session_id]["name"] == "New session"
        assert listed[session_id]["ask"] is True
        assert "listing_id" not in listed[session_id]
        assert listed[plain_id]["name"] == "New session"

    reopened = _app(tmp_path, monkeypatch)
    with TestClient(reopened) as client:
        client.cookies.set(ACCOUNT_COOKIE, seal(user_id, _SECRET))
        again = {row["session_id"]: row for row in client.get("/sessions").json()["sessions"]}
        assert again[session_id]["name"] == "New session"
        assert again[session_id]["ask"] is True


def test_list_shows_the_name_and_waiting_flag_after_a_new_process(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        user_id = attach_investor(app, client)
        app.state.listing_store.save_listing(_listing("lst-1", "12 King Street"))
        app.state.listing_store.save_listing(_listing("lst-2", "4 Queen Street"))
        waiting_id = client.post("/listings/lst-1/thread").json()["session_id"]
        quiet_id = client.post("/listings/lst-2/thread").json()["session_id"]
        plain_id = client.post("/sessions").json()["session_id"]
        app.state.session_store.keep_card(
            waiting_id,
            key_hash(user_id),
            "submit_offer",
            {"property": "12 King Street", "price": 900000, "terms": "all cash"},
        )
        listed = client.get("/sessions").json()["sessions"]
        by_id = {row["session_id"]: row for row in listed}
        assert by_id[waiting_id]["listing_id"] == "lst-1"
        assert by_id[waiting_id]["name"] == "New session"
        assert by_id[waiting_id]["listing_label"] == "12 King Street"
        assert by_id[waiting_id]["waiting"] is True
        assert by_id[waiting_id]["tool"] == "submit_offer"
        assert by_id[waiting_id]["arguments"] == {
            "property": "12 King Street",
            "price": 900000,
            "terms": "all cash",
        }
        assert by_id[quiet_id]["listing_id"] == "lst-2"
        assert by_id[quiet_id]["name"] == "New session"
        assert by_id[quiet_id]["listing_label"] == "4 Queen Street"
        assert by_id[quiet_id]["waiting"] is False
        assert by_id[plain_id]["name"] == "New session"

    reopened = _app(tmp_path, monkeypatch)
    with TestClient(reopened) as client:
        client.cookies.set(ACCOUNT_COOKIE, seal(user_id, _SECRET))
        again = {row["session_id"]: row for row in client.get("/sessions").json()["sessions"]}
        assert again[waiting_id]["waiting"] is True
        assert again[waiting_id]["name"] == "New session"
        assert again[waiting_id]["listing_label"] == "12 King Street"


def test_first_question_sets_default_title_and_rename_persists(tmp_path, monkeypatch):
    question = "What is the cap rate on retail assets in Austin?"
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        user_id = attach_investor(app, client)
        session_id = client.post("/sessions").json()["session_id"]
        assert client.get("/sessions").json()["sessions"][0]["name"] == "New session"
        app.state.session_store.append_user(session_id, question)
        listed = {row["session_id"]: row for row in client.get("/sessions").json()["sessions"]}
        assert listed[session_id]["name"] == session_title_from_question(question)
        renamed = client.patch(f"/sessions/{session_id}", json={"name": "Austin retail"})
        assert renamed.status_code == 200
        assert renamed.json() == {"session_id": session_id, "name": "Austin retail"}

    reopened = _app(tmp_path, monkeypatch)
    with TestClient(reopened) as client:
        client.cookies.set(ACCOUNT_COOKIE, seal(user_id, _SECRET))
        again = {row["session_id"]: row for row in client.get("/sessions").json()["sessions"]}
        assert again[session_id]["name"] == "Austin retail"
