"""Redis job records. Create, bump progress, then mark done."""

import asyncio
import json
import logging
from datetime import datetime

import fakeredis

from src.agent.adapters.job_store import create, get, summary, update


def test_create_then_progress_then_done(caplog):
    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        job = await create(client, kind="listing-batch", total=2)
        assert job["status"] == "pending"
        assert job["processed"] == 0
        assert job["total"] == 2
        assert datetime.fromisoformat(job["created"]).tzinfo is not None
        assert job["finished"] is None
        assert "events" not in job
        with caplog.at_level(logging.INFO, logger="job"):
            running = await update(client, job["id"], status="running")
        assert f"job {job['id']} pending -> running" in caplog.text
        assert running["status"] == "running"
        assert running["created"] == job["created"]
        assert running["finished"] is None
        assert [item["status"] for item in running["events"]] == ["running"]
        assert datetime.fromisoformat(running["events"][0]["at"]).tzinfo is not None
        assert running["trace_id"]
        assert running["events"][0]["trace_id"] == running["trace_id"]
        mid = await update(client, job["id"], processed=1)
        assert mid["processed"] == 1
        assert mid["events"] == running["events"]
        done = await update(client, job["id"], processed=2, status="done", result=["a", "b"])
        assert done["status"] == "done"
        assert done["processed"] == 2
        assert done["result"] == ["a", "b"]
        assert done["created"] == job["created"]
        assert datetime.fromisoformat(done["finished"]).tzinfo is not None
        assert [item["status"] for item in done["events"]] == ["running", "done"]
        assert done["events"][1]["at"] == done["finished"]
        stored = await get(client, job["id"])
        assert stored == done
        again = await update(client, job["id"], status="done")
        assert again["finished"] == done["finished"]
        assert again["events"] == done["events"]
        resumed = await update(client, job["id"], status="running")
        assert resumed["finished"] is None
        ttl = await client.ttl(f"job:{job['id']}")
        assert 0 < ttl <= 604800

    asyncio.run(body())


def test_status_trace_keeps_the_last_32_hops():
    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        job = await create(client, kind="listing-batch", total=1)
        await update(client, job["id"], status="running")
        last = "running"
        for index in range(32):
            last = "done" if index % 2 == 0 else "running"
            await update(client, job["id"], status=last)
        stored = await get(client, job["id"])
        assert len(stored["events"]) == 32
        assert stored["events"][-1]["status"] == last
        assert stored["events"][0]["status"] == "done"

    asyncio.run(body())


def test_summary_counts_jobs_and_ignores_the_lock():
    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        await client.set(
            "job:done-1",
            json.dumps(
                {
                    "status": "done",
                    "created": "2026-12-17T00:00:00+00:00",
                    "finished": "2026-12-17T00:00:02+00:00",
                }
            ),
        )
        await client.set(
            "job:done-2",
            json.dumps(
                {
                    "status": "done",
                    "created": "2026-12-17T00:00:00+00:00",
                    "finished": "2026-12-17T00:00:04+00:00",
                }
            ),
        )
        await client.set(
            "job:err",
            json.dumps(
                {
                    "status": "error",
                    "created": "2026-12-17T00:00:00+00:00",
                    "finished": "2026-12-17T00:00:01+00:00",
                }
            ),
        )
        job = await create(client, kind="ingest")
        await client.set(f"job:{job['id']}:lock", "1")
        snap = await summary(client)
        assert snap["pending"] == 1
        assert snap["done"] == 2
        assert snap["error"] == 1
        assert snap["running"] == 0
        assert snap["duration_ms_p50"] == 2000.0

    asyncio.run(body())
