"""Redis job records. Create, bump progress, then mark done."""

import asyncio

import fakeredis

from src.agent.adapters.job_store import create, get, update


def test_create_then_progress_then_done():
    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        job = await create(client, kind="listing-batch", total=2)
        assert job["status"] == "pending"
        assert job["processed"] == 0
        assert job["total"] == 2
        running = await update(client, job["id"], status="running")
        assert running["status"] == "running"
        mid = await update(client, job["id"], processed=1)
        assert mid["processed"] == 1
        done = await update(client, job["id"], processed=2, status="done", result=["a", "b"])
        assert done["status"] == "done"
        assert done["processed"] == 2
        assert done["result"] == ["a", "b"]
        stored = await get(client, job["id"])
        assert stored == done
        ttl = await client.ttl(f"job:{job['id']}")
        assert 0 < ttl <= 604800

    asyncio.run(body())
