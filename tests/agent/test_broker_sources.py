"""A broker lists and deletes their sources, and lists only their ingest jobs."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from src.agent.adapters.job_store import create
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.domain.listing import Listing, Source
from tests.agent.test_broker_listings import _app, _sign

_WHEN = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _source(broker_id: str, source_id: str) -> Source:
    return Source(
        id=source_id,
        broker_id=broker_id,
        kind="file",
        locator=f"{source_id}.txt",
        body="address: 1 Main St\ncity: Austin\n",
        submitted_at=_WHEN,
    )


def _listing(broker_id: str, listing_id: str, source_id: str) -> Listing:
    return Listing(
        id=listing_id,
        broker_id=broker_id,
        address="1 Main St",
        city="Austin",
        price=100.0,
        source_id=source_id,
    )


def test_upload_list_is_only_that_brokers_ingest_and_delete_removes_listings(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        owner = _sign(app, client, "Broker")
        client.cookies.clear()
        other = _sign(app, client, "Broker")
        client.cookies.clear()
        investor = _sign(app, client, "Investor")
        store = app.state.listing_store
        store.save_source(_source(owner, "src-a"))
        store.save_source(_source(owner, "src-b"))
        store.save_source(_source(other, "src-c"))
        store.save_listing(_listing(owner, "lst-a", "src-a"))
        store.save_listing(_listing(owner, "lst-b", "src-b"))
        redis = app.state.redis

        async def plant():
            own_ingest = await create(redis, kind="ingest", total=1, started_by=owner)
            other_ingest = await create(redis, kind="ingest", total=1, started_by=other)
            batch = await create(
                redis, kind="listing-batch", total=1, questions=["price"], started_by=owner
            )
            compare = await create(
                redis,
                kind="shortlist-compare",
                total=1,
                questions=["compare"],
                started_by=investor,
            )
            investor_ingest = await create(redis, kind="ingest", total=1, started_by=investor)
            investor_batch = await create(
                redis, kind="listing-batch", total=1, questions=["noi"], started_by=investor
            )
            return (
                own_ingest,
                other_ingest["id"],
                batch["id"],
                compare["id"],
                investor_ingest["id"],
                investor_batch["id"],
            )

        own, other_id, batch_id, compare_id, investor_ingest_id, investor_batch_id = (
            client.portal.call(plant)
        )
        own_id = own["id"]
        client.cookies.set(ACCOUNT_COOKIE, seal(owner, app.state.account_secret))
        uploads = client.get("/desk/jobs")
        assert uploads.status_code == 200
        assert {row["id"] for row in uploads.json()["jobs"]} == {own_id}
        assert uploads.json()["jobs"] == [
            {
                "id": own_id,
                "kind": "ingest",
                "created": own["created"],
                "finished": None,
            }
        ]
        sources = client.get("/sources")
        assert sources.status_code == 200
        assert {row["id"] for row in sources.json()["sources"]} == {"src-a", "src-b"}
        assert {row["id"]: row["listing_count"] for row in sources.json()["sources"]} == {
            "src-a": 1,
            "src-b": 1,
        }

        client.cookies.set(ACCOUNT_COOKIE, seal(other, app.state.account_secret))
        assert {row["id"] for row in client.get("/sources").json()["sources"]} == {"src-c"}
        assert client.delete("/sources/src-a").status_code == 404
        assert store.listing("lst-a") is not None
        assert store.source("src-a") is not None

        client.cookies.set(ACCOUNT_COOKIE, seal(owner, app.state.account_secret))
        assert client.delete("/sources/src-a").status_code == 200
        assert store.source("src-a") is None
        assert store.listing("lst-a") is None
        assert store.listing("lst-b") is not None
        assert store.source("src-b") is not None
        assert store.source("src-c") is not None

        client.cookies.set(ACCOUNT_COOKIE, seal(investor, app.state.account_secret))
        refused = client.get("/desk/jobs")
        assert refused.status_code == 403
        assert own_id not in refused.text
        assert investor_ingest_id not in refused.text
        investor_jobs = client.get("/jobs")
        assert investor_jobs.status_code == 200
        investor_ids = {row["id"] for row in investor_jobs.json()["jobs"]}
        assert investor_ids == {investor_batch_id, compare_id}
        assert investor_ingest_id not in investor_ids
        assert own_id not in investor_ids
        assert batch_id not in investor_ids
        upload_ids = {row["id"] for row in uploads.json()["jobs"]}
        assert compare_id not in upload_ids
        assert other_id not in upload_ids
        assert batch_id not in upload_ids
