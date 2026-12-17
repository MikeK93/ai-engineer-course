"""Redis job records. Create, bump progress, then mark done."""

import asyncio
from datetime import datetime

import fakeredis

from src.agent.adapters.job_store import create, get, update


def test_create_then_progress_then_done():
    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        job = await create(client, kind="listing-batch", total=2)
        assert job["status"] == "pending"
        assert job["processed"] == 0
        assert job["total"] == 2
        assert datetime.fromisoformat(job["created"]).tzinfo is not None
        assert job["finished"] is None
        running = await update(client, job["id"], status="running")
        assert running["status"] == "running"
        assert running["created"] == job["created"]
        assert running["finished"] is None
        mid = await update(client, job["id"], processed=1)
        assert mid["processed"] == 1
        done = await update(client, job["id"], processed=2, status="done", result=["a", "b"])
        assert done["status"] == "done"
        assert done["processed"] == 2
        assert done["result"] == ["a", "b"]
        assert done["created"] == job["created"]
        assert datetime.fromisoformat(done["finished"]).tzinfo is not None
        stored = await get(client, job["id"])
        assert stored == done
        again = await update(client, job["id"], status="done")
        assert again["finished"] == done["finished"]
        resumed = await update(client, job["id"], status="running")
        assert resumed["finished"] is None
        ttl = await client.ttl(f"job:{job['id']}")
        assert 0 < ttl <= 604800

    asyncio.run(body())
