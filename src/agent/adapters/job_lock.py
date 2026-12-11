"""Per-job Redis lock. Public API: `hold_job_lock`."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

_TTL = 60


async def hold_job_lock(
    redis,
    job_id: str,
    work: Callable[[], Awaitable[Any]],
    *,
    ttl: int = _TTL,
) -> bool:
    """SET NX lock, refresh while `work` runs, then delete. False when not acquired."""
    key = f"job:{job_id}:lock"
    if not await redis.set(key, "1", nx=True, ex=ttl):
        return False
    task = asyncio.create_task(work())
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=ttl / 2)
            if not task.done():
                await redis.expire(key, ttl)
        await task
    finally:
        await redis.delete(key)
    return True
