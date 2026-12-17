"""Browser app routes: who am I, sign out, reopen a thread, read the waiting card."""

import fakeredis
from fastapi.testclient import TestClient

from src.agent.app.account_cookie import ACCOUNT_COOKIE
from src.agent.app.api import create_app
from tests.agent.investor_session import attach_investor

_OFFER = {"property": "12 King Street", "price": 900000, "terms": "all cash"}


def _app(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    return create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "USER_DB": str(tmp_path / "users.sqlite"),
            "API_ADMIN_TOKEN": "admin-token",
            "ADMIN_USERNAME": "root",
            "ADMIN_PASSWORD": "root-secret",
            "ACCOUNT_COOKIE_SECRET": "cookie-secret",
        }
    )


def test_me_and_logout(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        anonymous = client.get("/me")
        assert anonymous.status_code == 401
        assert anonymous.json() == {"error": "sign in required"}
        client.cookies.set(ACCOUNT_COOKIE, "forged.value")
        assert client.get("/me").status_code == 401
        client.cookies.clear()

        assert client.post("/login", data={"username": "root", "password": "root-secret"}).status_code == 200
        me = client.get("/me")
        assert me.status_code == 200
        assert me.json() == {"username": "root", "role": "admin"}

        out = client.post("/logout")
        assert out.status_code == 204
        assert out.text == ""
        cleared = out.headers.get("set-cookie", "").lower()
        assert f"{ACCOUNT_COOKIE}=" in cleared and "httponly" in cleared
        assert client.cookies.get(ACCOUNT_COOKIE) is None
        assert client.get("/me").status_code == 401
        assert client.post("/logout").status_code == 204


def test_messages_and_card_are_owner_only(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        client.cookies.clear()
        owner_id = attach_investor(app, client)
        session_id = client.post("/listings/lst-1/thread").json()["session_id"]
        store = app.state.session_store
        assert client.get(f"/sessions/{session_id}/messages").json() == {"messages": []}
        store.append_exchange(session_id, "What is the price?", "It is 2.")
        owner_digest = app.state.user_store.by_id(owner_id).key_hash
        assert client.get("/me").json() == {
            "username": app.state.user_store.by_id(owner_id).username,
            "role": "investor",
        }

        empty = client.get(f"/sessions/{session_id}/card")
        assert empty.status_code == 404
        assert empty.json() == {"error": "no card"}

        store.keep_card(session_id, owner_digest, "submit_offer", dict(_OFFER))
        messages = client.get(f"/sessions/{session_id}/messages")
        assert messages.status_code == 200
        rows = messages.json()["messages"]
        assert [(row["role"], row["content"]) for row in rows] == [
            ("user", "What is the price?"),
            ("assistant", "It is 2."),
        ]
        assert all(row["at"] for row in rows)
        card = client.get(f"/sessions/{session_id}/card")
        assert card.status_code == 200
        assert card.json() == {"tool": "submit_offer", "arguments": _OFFER}
        assert store.card(session_id, owner_digest) == ("submit_offer", _OFFER)

        missing_messages = client.get("/sessions/missing/messages")
        missing_card = client.get("/sessions/missing/card")
        assert missing_messages.status_code == 404
        assert missing_messages.json() == {"error": "unknown session"}
        assert missing_card.status_code == 404
        assert missing_card.json() == {"error": "no card"}

        client.cookies.clear()
        signed_out_messages = client.get(f"/sessions/{session_id}/messages")
        signed_out_card = client.get(f"/sessions/{session_id}/card")
        assert signed_out_messages.status_code == 404
        assert signed_out_messages.json() == missing_messages.json()
        assert signed_out_card.json() == {"error": "no card"}

        attach_investor(app, client)
        for path in ("messages", "card"):
            denied = client.get(f"/sessions/{session_id}/{path}")
            assert denied.status_code == 404
            assert "What is the price?" not in denied.text
            assert "King Street" not in denied.text
        assert client.get(f"/sessions/{session_id}/messages").json() == missing_messages.json()
        assert client.get(f"/sessions/{session_id}/card").json() == {"error": "no card"}

        client.post("/logout")
        client.post("/login", data={"username": "root", "password": "root-secret"})
        assert client.get("/me").json()["role"] == "admin"
        assert client.get(f"/sessions/{session_id}/messages").json() == missing_messages.json()
        assert client.get(f"/sessions/{session_id}/card").json() == {"error": "no card"}
