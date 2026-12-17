"""Retry runs a failed job again and leaves a started side effect stopped."""

import asyncio
from datetime import datetime, timezone

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.job_store import create, get, update
from src.agent.adapters.listing_store import SqliteListingStore
from src.agent.app.account_cookie import ACCOUNT_COOKIE
from src.agent.app.job_runner import run_job
from src.agent.domain.listing import Source
from tests.agent.test_broker_listings import _app, _sign

_CARD = """address: 1 Main St
city: Austin
price: 7
noi: 3
cap_rate: 0.2
size: 11
as_of: 2024-06-01
"""


class _Queue:
    def __init__(self) -> None:
        self.ids: list[str] = []

    async def enqueue_run(self, job_id: str) -> None:
        self.ids.append(job_id)

    async def enqueue_resume(self, job_id: str) -> None:
        raise AssertionError(job_id)


def test_owner_and_admin_retry_a_failed_job_and_a_side_effect_stays_stopped(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    queue = _Queue()
    with TestClient(app) as client:
        app.state.job_queue = queue
        owner = _sign(app, client, "Broker")
        client.cookies.clear()
        other = _sign(app, client, "Broker")
        client.cookies.clear()
        admin = _sign(app, client, "Admin")
        client.cookies.clear()
        redis = app.state.redis

        async def plant():
            failed = await create(redis, kind="ingest", total=1, started_by=owner)
            await update(redis, failed["id"], status="error", error="index down")
            done_ingest = await create(redis, kind="ingest", total=1, started_by=owner)
            await update(
                redis,
                done_ingest["id"],
                status="done",
                result={"already_stored": True},
                processed=1,
            )
            done_batch = await create(redis, kind="listing-batch", total=1, started_by=owner)
            await update(redis, done_batch["id"], status="done")
            effect = await create(redis, kind="listing-batch", total=1, started_by=owner)
            await update(
                redis,
                effect["id"],
                status="error",
                error="side effect already started",
                effect_started=True,
            )
            return failed["id"], done_ingest["id"], done_batch["id"], effect["id"]

        failed_id, done_ingest_id, done_batch_id, effect_id = client.portal.call(plant)

        client.cookies.clear()
        assert client.post(f"/jobs/{failed_id}/retry").status_code == 403

        client.cookies.set(ACCOUNT_COOKIE, seal_for(app, other))
        assert client.post(f"/jobs/{failed_id}/retry").status_code == 404
        assert queue.ids == []

        client.cookies.set(ACCOUNT_COOKIE, seal_for(app, owner))
        denied = client.post(f"/jobs/{done_batch_id}/retry")
        assert denied.status_code == 409
        assert denied.json()["error"] == "not failed"
        redone = client.post(f"/jobs/{done_ingest_id}/retry")
        assert redone.status_code == 202
        assert redone.json()["status"] == "pending"
        assert redone.json()["result"] is None
        assert queue.ids == [done_ingest_id]
        started = client.post(f"/jobs/{effect_id}/retry")
        assert started.status_code == 409
        assert started.json()["error"] == "side effect already started"
        queue.ids.clear()

        retried = client.post(f"/jobs/{failed_id}/retry")
        assert retried.status_code == 202
        assert retried.json()["status"] == "pending"
        assert retried.json()["error"] is None
        assert queue.ids == [failed_id]
        stored = client.portal.call(get, redis, failed_id)
        assert stored["status"] == "pending"
        assert stored["error"] is None
        assert stored["finished"] is None
        assert [item["status"] for item in stored["events"]] == ["error", "pending"]

        client.cookies.set(ACCOUNT_COOKIE, seal_for(app, admin))
        again = client.post(f"/jobs/{failed_id}/retry")
        assert again.status_code == 409


def seal_for(app, user_id: str) -> str:
    from src.agent.app.account_cookie import seal

    return seal(user_id, app.state.account_secret)


def test_done_question_job_is_not_run_again():
    async def body() -> None:
        redis = fakeredis.FakeAsyncRedis(decode_responses=True)
        job = await create(
            redis,
            kind="listing-batch",
            total=1,
            questions=["Submit an offer."],
        )
        await update(
            redis,
            job["id"],
            status="done",
            result=[{"stop": "answer", "answer": "kept"}],
        )
        await run_job(redis, {}, None, None, job["id"])
        stored = await get(redis, job["id"])
        assert stored["result"] == [{"stop": "answer", "answer": "kept"}]
        assert stored["status"] == "done"

    asyncio.run(body())


def test_ingest_retry_does_not_insert_the_listing_twice(tmp_path, monkeypatch):
    calls = {"n": 0}

    def ingest_file(*_args, **_kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("index down")
        return 1, None, "text"

    monkeypatch.setattr("src.agent.app.job_runner.ingest_file", ingest_file)
    monkeypatch.setattr("src.agent.app.job_runner._UPLOADS", tmp_path / "sources")
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    db = tmp_path / "listings.sqlite"
    store = SqliteListingStore(db)
    source = Source(
        id="src-1",
        broker_id="broker-1",
        kind="file",
        locator="card.html",
        body=_CARD,
        submitted_at=datetime.now(timezone.utc),
    )
    store.save_source(source)

    async def body() -> None:
        job = await create(redis, kind="ingest", total=1, source_id=source.id)
        env = {"LISTING_DB": str(db)}
        await run_job(redis, env, None, None, job["id"])
        failed = await get(redis, job["id"])
        assert failed["status"] == "error"
        assert len(store.for_broker(source.broker_id)) == 1
        await update(redis, job["id"], status="pending", error=None)
        await run_job(redis, env, None, None, job["id"])
        done = await get(redis, job["id"])
        assert done["status"] == "done"
        assert len(store.for_broker(source.broker_id)) == 1

    asyncio.run(body())
