"""Worker attempt logs. Status hops are covered on the job store."""

import asyncio
import logging

import fakeredis
import pytest

from src.agent.adapters.job_store import create, update
from src.agent.app.job_worker import process_job


def test_process_job_logs_start_and_finish(caplog):
    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        job = await create(client, kind="ingest")
        await update(client, job["id"], status="done")
        ctx = {"redis": client, "env": {}, "llm": None, "mcp": None}
        with caplog.at_level(logging.INFO, logger="job_worker"):
            await process_job(ctx, job["id"])
        text = caplog.text
        assert f"job {job['id']} start" in text
        assert f"job {job['id']} finished status=done" in text

    asyncio.run(body())


def test_process_job_logs_a_held_lock(caplog):
    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        job = await create(client, kind="ingest")
        await client.set(f"job:{job['id']}:lock", "1", ex=60)
        ctx = {"redis": client, "env": {}, "llm": None, "mcp": None}
        with caplog.at_level(logging.INFO, logger="job_worker"):
            await process_job(ctx, job["id"])
        assert f"job {job['id']} skip lock" in caplog.text

    asyncio.run(body())


def test_process_job_logs_the_error_type_and_reraises(monkeypatch, caplog):
    async def boom(*_args, **_kwargs):
        raise RuntimeError("secret question text")

    monkeypatch.setattr("src.agent.app.job_worker.run_job", boom)

    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        ctx = {"redis": client, "env": {}, "llm": None, "mcp": None}
        with caplog.at_level(logging.ERROR, logger="job_worker"):
            with pytest.raises(RuntimeError):
                await process_job(ctx, "job-1")
        assert "job job-1 failed: RuntimeError" in caplog.text
        assert "secret question text" not in caplog.text

    asyncio.run(body())
