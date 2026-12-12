"""Inline queue runs the job before the caller continues."""

import asyncio

from src.agent.adapters.job_queue import InlineJobQueue


def test_inline_queue_runs_before_return():
    seen: list[str] = []

    async def process(job_id: str) -> None:
        seen.append(job_id)

    async def body() -> None:
        queue = InlineJobQueue(process)
        await queue.enqueue_run("a")
        await queue.enqueue_resume("b")
        assert seen == ["a", "b"]

    asyncio.run(body())
