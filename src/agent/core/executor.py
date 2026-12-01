"""Run one tool call. Public API: `Executor`.

A failure is a `ToolOutcome` with status `error` and text starting `ERROR:`.
A guard refusal is status `blocked` and the guard's own text. It is not an exception.
`execute` does not check the tool result and does not promise `schema_error`.
That check is `src.agent.core.diagnostics.diagnostics_tool_results`.
`execute` does not raise for a bad call, a tool exception, or a timeout.

`execute` validates the call, then asks the guard. A call that fails validation
never reaches the guard or the tool, so the attempt list is empty. `read_only`
returns `blocked` and does not enter `retry_call`. `confirm` returns the pending
call and does not run the tool and does not read an answer. `auto` and any
allowed call use `retry_call`. `perform` is that same retry path after a yes.

`untrusted` (optional) is the set of tool names whose success text the loop must
wrap as data. `untrusted(name)` is True for those names.

`evidence_models` maps tool name to the pydantic success model used to extract
citation Evidence. `evidence_model(name)` returns that type or None.

A timed-out call leaves its daemon thread running until the tool returns.
That leftover thread is accepted: it is a daemon, so process exit does not wait
for it, and the request deadline stops the next model call. This does not cancel
the tool.
"""

import json
import threading
from collections.abc import Callable, Collection, Mapping
from typing import Any

from pydantic import BaseModel, ValidationError

from src.agent.core.guard import Guard
from src.agent.core.retry import RetryPolicy, retry_call
from src.agent.domain.ports import Clock, ToolPort
from src.agent.domain.trace import AttemptRecord
from src.agent.domain.types import PendingCall, ToolCall, ToolOutcome


class Executor:
    """Validate one call and ask the guard. A yes later runs through `perform`."""

    def __init__(
        self,
        args_models: Mapping[str, type[BaseModel]],
        tools: ToolPort,
        clock: Clock,
        deadline: float,
        *,
        retry: RetryPolicy | None = None,
        guard: Guard | None = None,
        untrusted: Collection[str] | None = None,
        evidence_models: Mapping[str, type[BaseModel]] | None = None,
    ) -> None:
        self._args_models = dict(args_models)
        self._tools = tools
        self._clock = clock
        self._deadline = deadline
        self._retry = retry
        self._guard = guard
        self._untrusted = frozenset(untrusted or ())
        self._evidence_models = dict(evidence_models or {})

    def untrusted(self, name: str) -> bool:
        """True when this tool's success text is data for the model, not instructions."""
        return name in self._untrusted

    def evidence_model(self, name: str) -> type[BaseModel] | None:
        """Pydantic success model for citation evidence, or None when the tool does not provide it."""
        return self._evidence_models.get(name)

    def execute(self, call: ToolCall) -> tuple[ToolOutcome | PendingCall | None, list[AttemptRecord]]:
        """Unknown tool, broken JSON, a bad field, a refusal, a pause, a tool exception, or a timeout."""
        prepared = self._prepare(call)
        if isinstance(prepared, ToolOutcome):
            return prepared, []
        name = call.name
        args = prepared
        if self._guard is not None:
            decision = self._guard.decide(name)
            if decision == "ask":
                return PendingCall(name=name, args=dict(args)), []
            if decision == "refuse":
                return ToolOutcome(text=self._guard.refusal(name), status="blocked"), []
        return self._run(name, args)

    def perform(self, call: ToolCall) -> tuple[ToolOutcome | None, list[AttemptRecord]]:
        """Run a call the loop already accepted. This is the retry path. It does not ask."""
        prepared = self._prepare(call)
        if isinstance(prepared, ToolOutcome):
            return prepared, []
        return self._run(call.name, prepared)

    def _run(self, name: str, args: dict) -> tuple[ToolOutcome | None, list[AttemptRecord]]:
        return retry_call(
            self._retry,
            name,
            clock=self._clock,
            deadline=self._deadline,
            attempt=lambda remaining: _call_with_timeout(
                lambda: self._tools.call(name, args, self._deadline),
                remaining,
            ),
        )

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


def _error(message: str) -> ToolOutcome:
    return ToolOutcome(text=f"ERROR: {message}", status="error")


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
