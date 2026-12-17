"""An admin lists accounts and opens one user's sessions. The key stays off the wire."""

from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.core.passwords import hash_password, password_ok
from src.agent.domain.listing import Listing
from src.agent.domain.user import User
from tests.agent.test_broker_listings import _app, _sign


def test_admin_lists_users_and_reads_one_users_sessions(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        investor = _sign(app, client, "Investor")
        client.cookies.clear()
        broker = _sign(app, client, "Broker")
        client.cookies.clear()
        admin = _sign(app, client, "Admin")
        client.cookies.clear()

        investor_user = app.state.user_store.by_id(investor)
        broker_user = app.state.user_store.by_id(broker)
        app.state.listing_store.save_listing(
            Listing(
                id="lst-1",
                broker_id=broker,
                address="1 Main St",
                city="Austin",
                source_id="src-1",
                published=True,
            )
        )
        app.state.watchlist_store.save(investor, "lst-1")
        sessions = app.state.session_store
        session_id = sessions.open_listing(investor_user.key_hash, "lst-1")
        sessions.append_exchange(session_id, "What is the price?", "It is 2.")
        other = sessions.create(broker_user.key_hash)
        sessions.append_exchange(other, "broker note", "broker answer")

        client.cookies.set(ACCOUNT_COOKIE, seal(admin, app.state.account_secret))
        listed = client.get("/admin/users")
        assert listed.status_code == 200
        usernames = {row["username"] for row in listed.json()["users"]}
        assert investor_user.username in usernames
        assert broker_user.username in usernames
        blob = listed.text
        assert investor_user.key_hash not in blob
        assert investor_user.password_hash not in blob

        detail = client.get(f"/admin/users/{investor}")
        assert detail.status_code == 200
        body = detail.json()
        assert body["username"] == investor_user.username
        assert body["role"] == "Investor"
        assert body["sessions"] == [
            {
                "session_id": session_id,
                "listing_id": "lst-1",
                "name": "1 Main St",
                "waiting": False,
            }
        ]
        assert body["saved"] == [
            {"listing_id": "lst-1", "address": "1 Main St", "city": "Austin"}
        ]
        assert investor_user.key_hash not in detail.text
        assert "broker answer" not in detail.text

        opened = client.get(f"/admin/users/{investor}/sessions/{session_id}")
        assert opened.status_code == 200
        assert opened.json() == {
            "messages": [
                {"role": "user", "content": "What is the price?"},
                {"role": "assistant", "content": "It is 2."},
            ]
        }
        stolen = client.get(f"/admin/users/{investor}/sessions/{other}")
        assert stolen.status_code == 404
        assert "broker answer" not in stolen.text

        broker_detail = client.get(f"/admin/users/{broker}")
        assert broker_detail.json()["listings"] == [
            {
                "id": "lst-1",
                "address": "1 Main St",
                "city": "Austin",
                "published": True,
            }
        ]

        missing = client.get("/admin/users/missing")
        assert missing.status_code == 404

        client.cookies.set(ACCOUNT_COOKIE, seal(investor, app.state.account_secret))
        assert client.get("/admin/users").status_code == 403
        assert client.get(f"/admin/users/{investor}/sessions/{session_id}").status_code == 403


def test_admin_sets_a_new_password_for_one_user(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    salt, digest = hash_password("old-secret")
    investor_id = "bench-investor"
    digest_key = key_hash(investor_id)
    app.state.user_store.save(
        User(
            id=investor_id,
            username="bench-investor",
            password_salt=salt,
            password_hash=digest,
            role="Investor",
            key_hash=digest_key,
        )
    )
    with TestClient(app) as client:
        admin = _sign(app, client, "Admin")
        client.cookies.set(ACCOUNT_COOKIE, seal(admin, app.state.account_secret))
        reset = client.post(
            f"/admin/users/{investor_id}/password",
            json={"password": "new-secret"},
        )
        assert reset.status_code == 204
        assert reset.content == b""
        stored = app.state.user_store.by_id(investor_id)
        assert stored is not None
        assert password_ok(stored, "new-secret") is True
        assert password_ok(stored, "old-secret") is False
        assert stored.key_hash == digest_key
        assert stored.username == "bench-investor"
        for secret in (
            "new-secret",
            "old-secret",
            stored.password_hash,
            stored.password_salt,
            stored.key_hash,
            "password_hash",
            "password_salt",
            "key_hash",
        ):
            assert secret not in reset.text

        empty = client.post(
            f"/admin/users/{investor_id}/password",
            json={"password": ""},
        )
        assert empty.status_code == 400
        assert password_ok(app.state.user_store.by_id(investor_id), "new-secret") is True

        missing = client.post(
            "/admin/users/missing/password",
            json={"password": "another-secret"},
        )
        assert missing.status_code == 404
        assert missing.json() == {"error": "not found"}

        client.cookies.set(ACCOUNT_COOKIE, seal(investor_id, app.state.account_secret))
        denied = client.post(
            f"/admin/users/{investor_id}/password",
            json={"password": "stolen-secret"},
        )
        assert denied.status_code == 403
        kept = app.state.user_store.by_id(investor_id)
        assert kept is not None
        assert password_ok(kept, "new-secret") is True
        assert password_ok(kept, "stolen-secret") is False

    text = (tmp_path / "users.sqlite").read_bytes().decode("utf-8", errors="ignore")
    assert "new-secret" not in text
    assert "old-secret" not in text
