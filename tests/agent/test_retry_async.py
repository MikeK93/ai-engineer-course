"""Async retry waits with asyncio.sleep. The sync pause is not used."""

import asyncio
import time

from src.agent.core.retry import RetryPolicy, aretry_call
from src.agent.domain.types import ToolOutcome


class _Clock:
    def now(self) -> float:
        return 0.0


def _no_sync_sleep(_delay: float) -> None:
    raise AssertionError("sync sleep")


def test_apause_yields_while_it_waits():
    policy = RetryPolicy({"search": True}, jitter=lambda: 0.0)
    flag = asyncio.Event()

    async def marker() -> None:
        await asyncio.sleep(0.05)
        flag.set()

    async def body() -> None:
        asyncio.create_task(marker())
        await policy.apause(1, remaining=5)
        assert flag.is_set()

    started = time.perf_counter()
    asyncio.run(body())
    assert time.perf_counter() - started >= 0.4


def test_aretry_awaits_apause_and_keeps_safe_rules():
    policy = RetryPolicy({"search": True}, sleep=_no_sync_sleep, jitter=lambda: 0.0)
    calls = {"n": 0}

    async def attempt(_remaining: float) -> ToolOutcome:
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("timed out")
        return ToolOutcome(text="ok", status="ok")

    outcome, attempts = asyncio.run(
        aretry_call(policy, "search", clock=_Clock(), deadline=10, attempt=attempt)
    )
    assert outcome is not None and outcome.text == "ok"
    assert calls["n"] == 2
    assert [item.attempt for item in attempts] == [1, 2]

    async def boom(_remaining: float) -> ToolOutcome:
        raise RuntimeError("boom")

    bad, bad_attempts = asyncio.run(
        aretry_call(policy, "search", clock=_Clock(), deadline=10, attempt=boom)
    )
    assert bad is not None and "boom" in bad.text
    assert len(bad_attempts) == 1
