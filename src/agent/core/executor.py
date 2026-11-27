"""Run one tool call. Public API: `Executor`, `RetryPolicy`.

A failure is a `ToolOutcome` with status `error` and text starting `ERROR:`.
`execute` does not check the tool result and does not promise `schema_error`.
That check is `src.agent.core.diagnostics.diagnostics_tool_results`.
`execute` does not raise for a bad call, a tool exception, or a timeout.

A safe tool is retried after a timeout, a 503, or a 429. The pauses are 0.5s,
then 1s plus jitter, at most twice, and only when the pause still fits the
request deadline. Any other failure, and any tool that is not safe, runs once.
When those retries are used up, the text is `ERROR: unavailable`.
`execute` stores one `AttemptRecord` per try on `attempts`.

A timed-out call leaves its daemon thread running until the tool returns.
That leftover thread is accepted: it is a daemon, so process exit does not wait
for it, and the request deadline stops the next model call. This does not cancel
the tool.
"""

import json
import random
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import BaseModel, ValidationError

from src.agent.domain.ports import Clock, ToolPort
from src.agent.domain.trace import AttemptRecord
from src.agent.domain.types import ToolCall, ToolOutcome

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

    def pause(self, retry: int, remaining: float) -> bool:
        """Sleep before retry 1 or 2. False when `remaining` cannot hold the pause."""
        delay = 0.5 if retry == 1 else 1.0 + self._jitter()
        if remaining <= delay:
            return False
        self._sleep(delay)
        return True


class Executor:
    """Validate one call, then run it until the remaining deadline."""

    def __init__(
        self,
        args_models: Mapping[str, type[BaseModel]],
        tools: ToolPort,
        clock: Clock,
        deadline: float,
        *,
        retry: RetryPolicy | None = None,
    ) -> None:
        self._args_models = dict(args_models)
        self._tools = tools
        self._clock = clock
        self._deadline = deadline
        self._retry = retry
        self.attempts: list[AttemptRecord] = []

    def execute(self, call: ToolCall) -> ToolOutcome:
        """Unknown tool, broken JSON, a bad field, a tool exception, or a timeout."""
        self.attempts = []
        prepared = self._prepare(call)
        if isinstance(prepared, ToolOutcome):
            return prepared
        return self._run(call.name, prepared)

    def _prepare(self, call: ToolCall) -> ToolOutcome | dict:
        model = self._args_models.get(call.name)
        if model is None:
            return _error(f"unknown tool {call.name}")
        try:
            payload = json.loads(call.arguments)
        except json.JSONDecodeError:
            return _error("arguments are not valid JSON")
        try:
            parsed = model.model_validate(payload)
        except ValidationError as exc:
            return _error(_field_errors(exc))
        return parsed.model_dump()

    def _run(self, name: str, args: dict) -> ToolOutcome:
        safe = self._retry is not None and self._retry.allows(name)
        failed = False
        for number in range(1, 4 if safe else 2):
            if number > 1 and not self._wait(number - 1):
                break
            remaining = self._deadline - self._clock.now()
            if remaining <= 0:
                return _error("unavailable" if failed else "timed out")
            started = self._clock.now()
            try:
                outcome = _call_with_timeout(
                    lambda: self._tools.call(name, args, self._deadline),
                    remaining,
                )
            except Exception as exc:
                self._record(number, type(exc).__name__, started)
                if not (safe and _retryable(exc)):
                    return _failure(exc)
                failed = True
                continue
            self._record(number, None, started)
            return outcome
        return _error("unavailable")

    def _record(self, attempt: int, error_class: str | None, started: float) -> None:
        self.attempts.append(
            AttemptRecord(
                attempt=attempt,
                error_class=error_class,
                ms=max(0, int((self._clock.now() - started) * 1000)),
            )
        )

    def _wait(self, retry: int) -> bool:
        policy = self._retry
        if policy is None:
            return False
        return policy.pause(retry, self._deadline - self._clock.now())


def _error(message: str) -> ToolOutcome:
    return ToolOutcome(text=f"ERROR: {message}", status="error")


def _failure(exc: BaseException) -> ToolOutcome:
    if isinstance(exc, TimeoutError):
        return _error("timed out")
    message = str(exc).strip() or exc.__class__.__name__
    return _error(message)


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    return getattr(exc, "code", None) in _RETRY_CODES


def _field_errors(exc: ValidationError) -> str:
    parts: list[str] = []
    for item in exc.errors():
        loc = item.get("loc") or ()
        names = [str(part) for part in loc if not isinstance(part, int)]
        field = ".".join(names) if names else "arguments"
        parts.append(f"{field}: {item.get('msg', 'invalid')}")
    return "; ".join(parts) if parts else "invalid arguments"


def _call_with_timeout(fn: Callable[[], ToolOutcome | None], timeout: float) -> ToolOutcome | None:
    """Run `fn` on a daemon thread. Raise TimeoutError if it is still running."""
    box: dict[str, Any] = {}

    def target() -> None:
        try:
            box["result"] = fn()
        except Exception as exc:
            box["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise TimeoutError(f"timed out after {timeout} s")
    if "error" in box:
        raise box["error"]
    return box["result"]
