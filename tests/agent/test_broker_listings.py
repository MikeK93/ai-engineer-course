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


def test_desk_edit_schema_fields_and_409_when_published(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        owner_id = _sign(app, client, "Broker")
        app.state.listing_store.save_listing(_listing(owner_id))
        edited = client.post(
            "/desk/listings/lst-1",
            json={"property_type": "office", "deal_type": "lease"},
        )
        assert edited.status_code == 200
        assert edited.json()["property_type"] == "office"
        assert edited.json()["deal_type"] == "lease"
        kept = app.state.listing_store.listing("lst-1")
        assert kept is not None
        assert kept.property_type == "office"
        assert kept.deal_type == "lease"
        assert client.post("/desk/listings/lst-1/publish").status_code == 200
        frozen = client.post(
            "/desk/listings/lst-1",
            json={"property_type": "retail"},
        )
        assert frozen.status_code == 409
        assert frozen.json()["error"] == "published"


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


def test_owner_deletes_one_listing_and_keeps_the_source(tmp_path, monkeypatch):
    from datetime import datetime, timezone

    from src.agent.domain.listing import Source

    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        owner_id = _sign(app, client, "Broker")
        source = Source(
            id="src-keep",
            broker_id=owner_id,
            kind="link",
            locator="https://example.com/om.pdf",
            submitted_at=datetime.now(timezone.utc),
        )
        app.state.listing_store.save_source(source)
        app.state.listing_store.save_listing(_listing(owner_id))
        app.state.listing_store.save_listing(
            _listing(owner_id).model_copy(update={"id": "lst-2"})
        )
        dropped = client.delete("/desk/listings/lst-1")
        assert dropped.status_code == 200
        assert dropped.json()["listing_id"] == "lst-1"
        assert app.state.listing_store.listing("lst-1") is None
        assert app.state.listing_store.listing("lst-2") is not None
        assert app.state.listing_store.source("src-keep") is not None
        assert [row["id"] for row in client.get("/desk/listings").json()["listings"]] == [
            "lst-2"
        ]


def test_admin_deletes_a_broker_listing_and_another_broker_gets_404(tmp_path, monkeypatch):
    from datetime import datetime, timezone

    from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
    from src.agent.domain.listing import Source

    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        owner_id = _sign(app, client, "Broker")
        client.cookies.clear()
        other_id = _sign(app, client, "Broker")
        client.cookies.clear()
        admin_id = _sign(app, client, "Admin")
        app.state.listing_store.save_source(
            Source(
                id="src-b",
                broker_id=owner_id,
                kind="link",
                locator="https://example.com/doc",
                submitted_at=datetime.now(timezone.utc),
            )
        )
        app.state.listing_store.save_listing(_listing(owner_id))
        client.cookies.set(ACCOUNT_COOKIE, seal(other_id, app.state.account_secret))
        assert client.delete("/desk/listings/lst-1").status_code == 404
        client.cookies.set(ACCOUNT_COOKIE, seal(admin_id, app.state.account_secret))
        assert client.delete("/desk/listings/lst-1").status_code == 200
        assert app.state.listing_store.listing("lst-1") is None
        assert app.state.listing_store.source("src-b") is not None


def test_source_document_redirects_for_owner_and_hides_from_others(tmp_path, monkeypatch):
    from datetime import datetime, timezone

    from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
    from src.agent.domain.listing import Source

    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        owner_id = _sign(app, client, "Broker")
        client.cookies.clear()
        other_id = _sign(app, client, "Broker")
        source = Source(
            id="src-link",
            broker_id=owner_id,
            kind="link",
            locator="https://example.com/offering",
            submitted_at=datetime.now(timezone.utc),
        )
        app.state.listing_store.save_source(source)
        client.cookies.set(ACCOUNT_COOKIE, seal(other_id, app.state.account_secret))
        assert client.get("/sources/src-link/document", follow_redirects=False).status_code == 404
        client.cookies.set(ACCOUNT_COOKIE, seal(owner_id, app.state.account_secret))
        opened = client.get("/sources/src-link/document", follow_redirects=False)
        assert opened.status_code == 302
        assert opened.headers["location"] == "https://example.com/offering"


def test_listing_detail_lists_ingest_jobs_and_who_submitted_them(tmp_path, monkeypatch):
    """The creating job, a later job for that source, and a re-upload. No initiator stays blank."""
    import json

    from src.agent.adapters.job_store import create, update

    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        owner_id = _sign(app, client, "Broker")
        username = f"Broker-{owner_id[:8]}"
        app.state.listing_store.save_listing(_listing(owner_id))
        app.state.listing_store.save_listing(
            _listing(owner_id).model_copy(update={"id": "lst-empty", "source_id": "src-none"})
        )

        async def seed():
            redis = app.state.redis

            async def put(created, **kwargs):
                name = kwargs.pop("started_by_name", None)
                job = await create(redis, **kwargs)
                raw = await redis.get(f"job:{job['id']}")
                record = json.loads(raw)
                record["created"] = created
                if name is not None:
                    record["started_by_name"] = name
                await redis.set(f"job:{job['id']}", json.dumps(record))
                return job["id"]

            created_id = await put(
                "2026-01-01T00:00:00+00:00",
                kind="ingest",
                total=1,
                started_by=owner_id,
                started_by_name=username,
                source_id="src-1",
            )
            await update(redis, created_id, status="done")
            later_id = await put(
                "2026-02-01T00:00:00+00:00",
                kind="ingest",
                total=1,
                started_by=owner_id,
                source_id="src-1",
            )
            await update(redis, later_id, status="error", error="again")
            reupload_id = await put(
                "2026-03-01T00:00:00+00:00",
                kind="ingest",
                total=1,
                started_by=owner_id,
                started_by_name=username,
                source_id="src-reupload",
            )
            await update(
                redis,
                reupload_id,
                status="done",
                result={"already_stored": True, "listing_ids": ["lst-1"]},
            )
            anon_id = await put(
                "2026-01-15T00:00:00+00:00",
                kind="ingest",
                total=1,
                source_id="src-1",
            )
            await put(
                "2026-04-01T00:00:00+00:00",
                kind="ingest",
                total=1,
                started_by=owner_id,
                source_id="src-other",
            )
            await put(
                "2026-05-01T00:00:00+00:00",
                kind="ocr",
                total=1,
                started_by=owner_id,
                source_id="src-1",
            )
            return {
                "created": created_id,
                "later": later_id,
                "reupload": reupload_id,
                "anon": anon_id,
            }

        ids = client.portal.call(seed)
        opened = client.get("/desk/listings/lst-1")
        assert opened.status_code == 200
        jobs = opened.json()["jobs"]
        assert [row["id"] for row in jobs] == [
            ids["reupload"],
            ids["later"],
            ids["anon"],
            ids["created"],
        ]
        by_id = {row["id"]: row for row in jobs}
        assert by_id[ids["created"]]["status"] == "done"
        assert by_id[ids["created"]]["initiator"] == username
        assert by_id[ids["created"]]["created"] == "2026-01-01T00:00:00+00:00"
        assert by_id[ids["later"]]["status"] == "error"
        assert by_id[ids["later"]]["initiator"] == username
        assert by_id[ids["reupload"]]["initiator"] == username
        assert by_id[ids["anon"]]["initiator"] is None
        assert by_id[ids["anon"]]["status"] == "pending"
        listed = client.get("/desk/listings")
        assert "jobs" not in listed.json()["listings"][0]
        assert client.get("/desk/listings/lst-empty").json()["jobs"] == []
