"""The owner lists, edits, publishes, and unpublishes. Another account cannot."""

import uuid

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash
from src.agent.adapters.key_budget import BudgetDecision
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.app.api import create_app
from src.agent.domain.listing import Listing
from src.agent.domain.user import User


def _app(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    return create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "USER_DB": str(tmp_path / "users.sqlite"),
            "LISTING_DB": str(tmp_path / "listings.sqlite"),
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "EVENT_DB": str(tmp_path / "events.sqlite"),
            "WATCHLIST_DB": str(tmp_path / "watch.sqlite"),
            "SENT_DB": str(tmp_path / "sent.sqlite"),
            "API_KEY_BUDGET_USD": "10",
            "ACCOUNT_COOKIE_SECRET": "cookie-secret",
        }
    )


def _sign(app, client, role: str) -> str:
    user_id = uuid.uuid4().hex
    app.state.user_store.save(
        User(
            id=user_id,
            username=f"{role}-{user_id[:8]}",
            password_salt="ab" * 16,
            password_hash="cd" * 32,
            role=role,
            key_hash=key_hash(user_id),
        )
    )
    client.cookies.set(ACCOUNT_COOKIE, seal(user_id, app.state.account_secret))
    return user_id


def _listing(broker_id: str) -> Listing:
    return Listing(
        id="lst-1",
        broker_id=broker_id,
        address="1 Main St",
        city="Austin",
        price=100.0,
        noi=10.0,
        cap_rate=0.1,
        size=5.0,
        as_of="2024-05-01",
        source_id="src-1",
        published=False,
    )


def _charge_spy(monkeypatch) -> list:
    charged: list = []

    async def _charge(*args, **kwargs):
        charged.append(args[1] if len(args) > 1 else kwargs.get("key_hash"))
        return BudgetDecision(200, {}, spent_usd=0.0)

    monkeypatch.setattr("src.agent.adapters.key_budget.charge", _charge)
    monkeypatch.setattr("src.agent.app.http.utils.deps.charge", _charge)
    return charged


def test_owner_publishes_then_unpublishes_and_another_broker_is_rejected(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    charged = _charge_spy(monkeypatch)
    with TestClient(app) as client:
        owner_id = _sign(app, client, "Broker")
        app.state.listing_store.save_listing(_listing(owner_id))
        listed = client.get("/desk/listings")
        assert listed.status_code == 200
        assert [row["id"] for row in listed.json()["listings"]] == ["lst-1"]
        opened = client.get("/desk/listings/lst-1")
        assert opened.status_code == 200
        assert opened.json()["published"] is False
        assert opened.json()["address"] == "1 Main St"
        assert opened.json()["city"] == "Austin"
        edited = client.post(
            "/desk/listings/lst-1",
            json={"price": 9.0, "noi": 8.0, "cap_rate": 0.2, "size": 3.0, "as_of": "2024-06-01"},
        )
        assert edited.status_code == 200
        assert edited.json()["price"] == 9.0
        assert edited.json()["city"] == "Austin"
        assert edited.json()["address"] == "1 Main St"
        assert client.post("/desk/listings/lst-1", json={"city": "Dallas"}).status_code == 422
        published = client.post("/desk/listings/lst-1/publish")
        assert published.status_code == 200
        assert published.json()["published"] is True
        assert [row.id for row in app.state.listing_store.catalog()] == ["lst-1"]
        before = len(charged)
        owner_cookie = client.cookies.get(ACCOUNT_COOKIE)
        client.cookies.clear()
        assert client.get("/listings/lst-1").status_code == 200
        assert client.get("/search", params={"q": "city Austin"}).status_code == 200
        assert len(charged) == before
        client.cookies.set(ACCOUNT_COOKIE, owner_cookie)
        unpublished = client.post("/desk/listings/lst-1/unpublish")
        assert unpublished.status_code == 200
        assert unpublished.json()["published"] is False
        assert app.state.listing_store.catalog() == []
        assert [row["id"] for row in client.get("/desk/listings").json()["listings"]] == ["lst-1"]

        client.cookies.clear()
        _sign(app, client, "Broker")
        assert client.get("/desk/listings").json()["listings"] == []
        assert client.get("/desk/listings/lst-1").status_code == 404
        assert client.post("/desk/listings/lst-1", json={"price": 1.0}).status_code == 404
        assert client.post("/desk/listings/lst-1/publish").status_code == 404
        assert client.post("/desk/listings/lst-1/unpublish").status_code == 404
        kept = app.state.listing_store.listing("lst-1")
        assert kept is not None
        assert kept.published is False
        assert kept.price == 9.0
        assert kept.city == "Austin"


def test_admin_publishes_their_own_listing_into_search(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        admin_id = _sign(app, client, "Admin")
        app.state.listing_store.save_listing(_listing(admin_id))
        app.state.listing_store.save_listing(
            _listing("someone-else").model_copy(update={"id": "lst-other"})
        )
        assert client.get("/listings/lst-1").status_code == 404
        assert client.get("/desk/engagement").status_code == 403
        listed = client.get("/desk/listings")
        assert listed.status_code == 200
        assert [row["id"] for row in listed.json()["listings"]] == ["lst-1"]
        published = client.post("/desk/listings/lst-1/publish")
        assert published.status_code == 200
        assert published.json()["published"] is True
        assert client.post("/desk/listings/lst-other/publish").status_code == 404
        client.cookies.clear()
        assert client.get("/listings/lst-1").status_code == 200
        found = client.get("/search", params={"q": "city Austin"})
        assert [row["id"] for row in found.json()["listings"]] == ["lst-1"]
        _sign(app, client, "Broker")
        assert client.post("/desk/listings/lst-1/unpublish").status_code == 404
        kept = app.state.listing_store.listing("lst-1")
        assert kept is not None and kept.published is True
