"""Run one tool call. Public API: `Executor`, `ArgDefaults`.

`aexecute` and `aperform` are the async twins. They wait with `asyncio.wait_for`
around `acall`. The sync path still uses `_call_with_timeout`.

A failure is a `ToolOutcome` with status `error` and text starting `ERROR:`.
A guard refusal is status `blocked` and the guard's own text. It is not an exception.
`execute` does not check the tool result and does not promise `schema_error`.
That check is `src.agent.core.diagnostics.diagnostics_tool_results`.
`execute` does not raise for a bad call, a tool exception, or a timeout.

`execute` applies optional arg defaults, validates the call, then asks the guard.
A call that fails validation never reaches the guard or the tool, so the attempt
list is empty. `read_only` returns `blocked` and does not enter `retry_call`.
`confirm` returns the pending call and does not run the tool and does not read
an answer. `auto` and any allowed call use `retry_call`. `perform` is that same
retry path after a yes.

Each attempt is capped by `max_call_seconds` (and by the request deadline). The
tool receives that shorter call deadline, so a timeout fault cannot burn the
whole request budget in one try.

`untrusted` (optional) is the set of tool names whose success text the loop must
wrap as data. `untrusted(name)` is True for those names.

`evidence_models` maps tool name to the pydantic success model used to extract
citation Evidence. `evidence_model(name)` returns that type or None.

`arg_defaults` (ctor or `set_arg_defaults`) rewrites raw args before validate
(e.g. search `property` from memory). `prepare` exposes the effective args so
the loop can record them and check repeats.

A timed-out call leaves its daemon thread running until the tool returns.
That leftover thread is accepted: it is a daemon, so process exit does not wait
for it, and the request deadline stops the next model call. This does not cancel
the tool.
"""

import asyncio
import json
import threading
from collections.abc import Callable, Collection, Mapping
from typing import Any

from pydantic import BaseModel, ValidationError

from src.agent.core.guard import Guard
from src.agent.core.retry import RetryPolicy, aretry_call, retry_call
from src.agent.domain.ports import Clock, ToolPort
from src.agent.domain.trace import AttemptRecord
from src.agent.domain.types import PendingCall, ToolCall, ToolOutcome

ArgDefaults = Callable[[str, dict[str, Any]], dict[str, Any]]


class Executor:
    """Validate one call and ask the guard. A yes later runs through `perform`."""

    def __init__(
        self,
        args_models: Mapping[str, type[BaseModel]],
        tools: ToolPort,
        clock: Clock,
        deadline: float,
        *,
        max_call_seconds: float | None = None,
        retry: RetryPolicy | None = None,
        guard: Guard | None = None,
        untrusted: Collection[str] | None = None,
        evidence_models: Mapping[str, type[BaseModel]] | None = None,
        arg_defaults: ArgDefaults | None = None,
    ) -> None:
        self._args_models = dict(args_models)
        self._tools = tools
        self._clock = clock
        self._deadline = deadline
        self._max_call_seconds = max_call_seconds
        self._retry = retry
        self._guard = guard
        self._untrusted = frozenset(untrusted or ())
        self._evidence_models = dict(evidence_models or {})
        self._arg_defaults = arg_defaults

    def set_arg_defaults(self, defaults: ArgDefaults | None) -> None:
        """Replace arg defaults (e.g. per-turn memory profile from the loop)."""
        self._arg_defaults = defaults

    def prepare(self, call: ToolCall) -> ToolOutcome | dict[str, Any]:
        """Apply defaults, validate, and return effective args (or an error outcome)."""
        return self._prepare(call)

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

    async def aexecute(
        self, call: ToolCall
    ) -> tuple[ToolOutcome | PendingCall | None, list[AttemptRecord]]:
        """Async `execute`. A slow `acall` is cancelled when the call budget ends."""
        prepared = self._prepare(call)
        if isinstance(prepared, ToolOutcome):
            return prepared, []
        if self._guard is not None:
            decision = self._guard.decide(call.name)
            if decision == "ask":
                return PendingCall(name=call.name, args=dict(prepared)), []
            if decision == "refuse":
                return ToolOutcome(text=self._guard.refusal(call.name), status="blocked"), []
        return await self._arun(call.name, prepared)

    async def aperform(self, call: ToolCall) -> tuple[ToolOutcome | None, list[AttemptRecord]]:
        """Async `perform`. Same retry path, no guard question."""
        prepared = self._prepare(call)
        if isinstance(prepared, ToolOutcome):
            return prepared, []
        return await self._arun(call.name, prepared)

    def _run(self, name: str, args: dict) -> tuple[ToolOutcome | None, list[AttemptRecord]]:
        return retry_call(
            self._retry,
            name,
            clock=self._clock,
            deadline=self._deadline,
            attempt=lambda remaining: self._attempt(name, args, remaining),
        )

    async def _arun(self, name: str, args: dict) -> tuple[ToolOutcome | None, list[AttemptRecord]]:
        return await aretry_call(
            self._retry,
            name,
            clock=self._clock,
            deadline=self._deadline,
            attempt=lambda remaining: self._aattempt(name, args, remaining),
        )

    def _attempt(self, name: str, args: dict, remaining: float) -> ToolOutcome | None:
        """One try: join timeout and tool deadline share the same per-call budget."""
        budget = remaining if self._max_call_seconds is None else min(remaining, self._max_call_seconds)
        call_deadline = min(self._deadline, self._clock.now() + budget)
        return _call_with_timeout(
            lambda: self._tools.call(name, dict(args), call_deadline),
            budget,
        )

    async def _aattempt(self, name: str, args: dict, remaining: float) -> ToolOutcome | None:
        budget = remaining if self._max_call_seconds is None else min(remaining, self._max_call_seconds)
        call_deadline = min(self._deadline, self._clock.now() + budget)
        return await asyncio.wait_for(self._tools.acall(name, dict(args), call_deadline), budget)

    def _prepare(self, call: ToolCall) -> ToolOutcome | dict[str, Any]:
        model = self._args_models.get(call.name)
        if model is None:
            return _error(f"unknown tool {call.name}")
        try:
            payload = json.loads(call.arguments)
        except json.JSONDecodeError:
            return _error("arguments are not valid JSON")
        if not isinstance(payload, dict):
            return _error("arguments must be a JSON object")
        raw = dict(payload)
        if self._arg_defaults is not None:
            raw = self._arg_defaults(call.name, raw)
        try:
            parsed = model.model_validate(raw)
        except ValidationError as exc:
            return _error(_field_errors(exc))
        return parsed.model_dump(exclude_none=True)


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
