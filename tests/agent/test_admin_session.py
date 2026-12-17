"""Admin opens one session from a guardrail event. There is no session index."""

from datetime import datetime, timezone

import fakeredis
from fastapi.testclient import TestClient

from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.app.api import create_app
from src.agent.core.guardrail_events import record_event
from src.agent.core.pii_mask import mask_pii
from src.agent.domain.listing import Listing
from tests.agent.test_broker_listings import _app, _sign

_EMAIL = "ada.lovelace@example.com"
_PHONE = "+380501234567"
_IPN = "1234567899"
_WHEN = datetime(2026, 12, 15, 16, 0, tzinfo=timezone.utc)
_RAW = f"Email {_EMAIL} or call {_PHONE} about ІПН {_IPN}."
_ANSWER = f"Contact {_EMAIL}, {_PHONE}, tax {_IPN}."


def test_event_session_returns_masked_transcript_and_other_ids_are_rejected(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        investor = _sign(app, client, "Investor")
        client.cookies.clear()
        broker = _sign(app, client, "Broker")
        client.cookies.clear()
        admin = _sign(app, client, "Admin")
        client.cookies.clear()
        app.state.listing_store.save_listing(
            Listing(
                id="lst-1",
                broker_id=broker,
                address="1 Main St",
                city="Austin",
                source_id="src-1",
            )
        )
        sessions = app.state.session_store
        session_id = sessions.create("investor-hash")
        sessions.append_exchange(session_id, _RAW, _ANSWER)
        other_id = sessions.create("investor-hash")
        sessions.append_exchange(other_id, "unrelated question", "unrelated answer")
        record_event(
            app.state.event_store,
            time=_WHEN,
            kind="pii",
            listing_id="lst-1",
            outcome="masked",
            question=_RAW,
            session_id=session_id,
        )

        client.cookies.set(ACCOUNT_COOKIE, seal(admin, app.state.account_secret))
        copied = client.get("/admin/guardrails").json()["events"][0]["session_id"]
        assert copied == session_id
        opened = client.get(f"/admin/sessions/{copied}")
        assert opened.status_code == 200
        assert opened.json() == {
            "messages": [
                {"role": "user", "content": mask_pii(_RAW)},
                {"role": "assistant", "content": mask_pii(_ANSWER)},
            ]
        }
        assert _EMAIL not in opened.text
        assert _PHONE not in opened.text
        assert _IPN not in opened.text
        assert "[EMAIL]" in opened.text
        assert "[PHONE]" in opened.text
        assert "[IPN]" in opened.text
        admin_user = app.state.user_store.by_id(admin)
        assert admin_user.password_hash not in opened.text
        assert admin_user.key_hash not in opened.text
        assert "unrelated answer" not in opened.text

        rejected = client.get(f"/admin/sessions/{other_id}")
        assert rejected.status_code == 404
        assert "unrelated answer" not in rejected.text
        assert client.get("/admin/sessions").status_code == 404
        own = client.get("/sessions")
        assert own.status_code == 200
        assert session_id not in own.text
        assert other_id not in own.text

        client.cookies.set(ACCOUNT_COOKIE, seal(broker, app.state.account_secret))
        desk = client.get("/desk/guardrails")
        assert desk.json()["events"] == [
            {
                "time": _WHEN.isoformat(),
                "kind": "pii",
                "listing_id": "lst-1",
                "outcome": "masked",
            }
        ]
        assert session_id not in desk.text
        assert "[EMAIL]" not in desk.text
        assert _EMAIL not in desk.text
        blocked = client.get(f"/admin/sessions/{session_id}")
        assert blocked.status_code == 403
        assert _EMAIL not in blocked.text

        client.cookies.set(ACCOUNT_COOKIE, seal(investor, app.state.account_secret))
        assert client.get(f"/admin/sessions/{session_id}").status_code == 403

        client.cookies.clear()
        assert client.get(f"/admin/sessions/{session_id}").status_code == 403


def test_seed_bearer_without_admin_cookie_is_forbidden_on_guardrails_and_session(
    tmp_path, monkeypatch
):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "USER_DB": str(tmp_path / "users.sqlite"),
            "LISTING_DB": str(tmp_path / "listings.sqlite"),
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "EVENT_DB": str(tmp_path / "events.sqlite"),
            "WATCHLIST_DB": str(tmp_path / "watch.sqlite"),
            "SENT_DB": str(tmp_path / "sent.sqlite"),
            "API_KEY_DB": str(tmp_path / "keys.sqlite"),
            "API_ADMIN_TOKEN": "admin-token",
            "API_KEY_BUDGET_USD": "10",
            "ACCOUNT_COOKIE_SECRET": "cookie-secret",
        }
    )
    bearer = {"Authorization": "Bearer admin-token"}
    with TestClient(app) as client:
        broker = _sign(app, client, "Broker")
        client.cookies.clear()
        _sign(app, client, "Admin")
        app.state.listing_store.save_listing(
            Listing(
                id="lst-1",
                broker_id=broker,
                address="1 Main St",
                city="Austin",
                source_id="src-1",
            )
        )
        sessions = app.state.session_store
        session_id = sessions.create("investor-hash")
        sessions.append_exchange(session_id, _RAW, _ANSWER)
        record_event(
            app.state.event_store,
            time=_WHEN,
            kind="pii",
            listing_id="lst-1",
            outcome="masked",
            question=_RAW,
            session_id=session_id,
        )

        client.cookies.clear()
        guardrails = client.get("/admin/guardrails", headers=bearer)
        assert guardrails.status_code == 403
        assert _EMAIL not in guardrails.text
        opened = client.get(f"/admin/sessions/{session_id}", headers=bearer)
        assert opened.status_code == 403
        assert _EMAIL not in opened.text
