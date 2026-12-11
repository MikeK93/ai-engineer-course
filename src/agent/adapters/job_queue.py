"""Job queues. Public API: `InlineJobQueue`, `ArqJobQueue`.

`InlineJobQueue` runs the coroutine before the HTTP handler returns (tests).
`ArqJobQueue` only enqueues; the worker process runs the job.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

RunJob = Callable[[str], Awaitable[None]]


class InlineJobQueue:
    """Run `process(job_id)` inline. Used by TestClient and local sync paths."""

    def __init__(self, process: RunJob) -> None:
        self._process = process

    async def enqueue_run(self, job_id: str) -> None:
        await self._process(job_id)

    async def enqueue_resume(self, job_id: str) -> None:
        await self._process(job_id)


class ArqJobQueue:
    """Enqueue `process_job` on arq. `_job_id` is `run:{id}` or `resume:{id}`."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def enqueue_run(self, job_id: str) -> None:
        await self._pool.enqueue_job("process_job", job_id, _job_id=f"run:{job_id}")

    async def enqueue_resume(self, job_id: str) -> None:
        await self._pool.enqueue_job("process_job", job_id, _job_id=f"resume:{job_id}")
