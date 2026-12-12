"""Which failures may be tried again, and the loop that tries them.

Public API: `RetryPolicy`, `retry_call`, `aretry_call`.

A safe tool is retried after a timeout, a 503, or a 429. The pauses are 0.5s,
then 1s plus jitter, and only when the pause still fits the remaining deadline.
Any other failure, and any tool that is not safe, is tried once.

`retry_call` does not run the tool. The caller passes one attempt. This loop
calls that attempt, records each try that started, and returns the outcome
with that list. When the retries are used up, or a pause will not fit, the
text is `ERROR: unavailable`.
"""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable, Mapping

from src.agent.domain.ports import Clock
from src.agent.domain.trace import AttemptRecord
from src.agent.domain.types import ToolOutcome

_RETRY_CODES = frozenset({503, 429})


class RetryPolicy:
    """Pauses for a safe tool: 0.5s, then 1s plus jitter, inside the deadline."""

    def __init__(
        self,
        safe: Mapping[str, bool],
        *,
        sleep: Callable[[float], None] | None = None,
        jitter: Callable[[], float] | None = None,
    ) -> None:
        self._safe = {name: bool(flag) for name, flag in safe.items()}
        self._sleep = sleep or time.sleep
        self._jitter = jitter or (lambda: random.uniform(0.0, 0.25))

    def allows(self, name: str) -> bool:
        """True only when this tool is marked safe."""
        return self._safe.get(name, False)

    def retryable(self, exc: BaseException) -> bool:
        """True for a timeout, a 503, or a 429."""
        if isinstance(exc, TimeoutError):
            return True
        return getattr(exc, "code", None) in _RETRY_CODES

    def pause(self, retry: int, remaining: float) -> bool:
        """Sleep before retry 1 or 2. False when `remaining` cannot hold the pause."""
        delay = 0.5 if retry == 1 else 1.0 + self._jitter()
        if remaining <= delay:
            return False
        self._sleep(delay)
        return True

    async def apause(self, retry: int, remaining: float) -> bool:
        """Same delays as `pause`, awaited so the event loop keeps running."""
        delay = 0.5 if retry == 1 else 1.0 + self._jitter()
        if remaining <= delay:
            return False
        await asyncio.sleep(delay)
        return True


def retry_call(
    policy: RetryPolicy | None,
    name: str,
    *,
    clock: Clock,
    deadline: float,
    attempt: Callable[[float], ToolOutcome | None],
) -> tuple[ToolOutcome | None, list[AttemptRecord]]:
    """Try one call. A safe tool may run three times. Return the outcome and each try that started."""
    safe = policy is not None and policy.allows(name)
    attempts: list[AttemptRecord] = []
    failed = False
    for number in range(1, 4 if safe else 2):
        if number > 1 and not _wait(policy, number - 1, clock, deadline):
            break
        remaining = deadline - clock.now()
        if remaining <= 0:
            return _error("unavailable" if failed else "timed out"), attempts
        started = clock.now()
        try:
            outcome = attempt(remaining)
        except Exception as exc:
            _record(attempts, clock, number, type(exc).__name__, started)
            if not (safe and policy is not None and policy.retryable(exc)):
                return _failure(exc), attempts
            failed = True
            continue
        _record(attempts, clock, number, None, started)
        return outcome, attempts
    return _error("unavailable"), attempts


async def aretry_call(
    policy: RetryPolicy | None,
    name: str,
    *,
    clock: Clock,
    deadline: float,
    attempt: Callable[[float], Awaitable[ToolOutcome | None]],
) -> tuple[ToolOutcome | None, list[AttemptRecord]]:
    """Async twin of `retry_call`. Backoff is `apause`, not `time.sleep`."""
    safe = policy is not None and policy.allows(name)
    attempts: list[AttemptRecord] = []
    failed = False
    for number in range(1, 4 if safe else 2):
        if number > 1 and not await _await_pause(policy, number - 1, clock, deadline):
            break
        remaining = deadline - clock.now()
        if remaining <= 0:
            return _error("unavailable" if failed else "timed out"), attempts
        started = clock.now()
        try:
            outcome = await attempt(remaining)
        except Exception as exc:
            _record(attempts, clock, number, type(exc).__name__, started)
            if not (safe and policy is not None and policy.retryable(exc)):
                return _failure(exc), attempts
            failed = True
            continue
        _record(attempts, clock, number, None, started)
        return outcome, attempts
    return _error("unavailable"), attempts


def _wait(policy: RetryPolicy | None, retry: int, clock: Clock, deadline: float) -> bool:
    if policy is None:
        return False
    return policy.pause(retry, deadline - clock.now())


async def _await_pause(policy: RetryPolicy | None, retry: int, clock: Clock, deadline: float) -> bool:
    if policy is None:
        return False
    return await policy.apause(retry, deadline - clock.now())


def _record(
    attempts: list[AttemptRecord],
    clock: Clock,
    attempt: int,
    error_class: str | None,
    started: float,
) -> None:
    attempts.append(
        AttemptRecord(
            attempt=attempt,
            error_class=error_class,
            ms=max(0, int((clock.now() - started) * 1000)),
        )
    )


def _error(message: str) -> ToolOutcome:
    return ToolOutcome(text=f"ERROR: {message}", status="error")


def _failure(exc: BaseException) -> ToolOutcome:
    if isinstance(exc, TimeoutError):
        return _error("timed out")
    message = str(exc).strip() or exc.__class__.__name__
    return _error(message)
