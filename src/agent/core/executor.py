"""Run one tool call. Public API: `Executor`.

A failure is a `ToolOutcome` with status `error` and text starting `ERROR:`.
`execute` does not check the tool result and does not promise `schema_error`.
That check is `src.agent.core.diagnostics.diagnostics_tool_results`.
`execute` does not raise for a bad call, a tool exception, or a timeout.

A timed-out call leaves its daemon thread running until the tool returns.
That leftover thread is accepted: it is a daemon, so process exit does not wait
for it, and the request deadline stops the next model call. This does not cancel
the tool.
"""

import json
import threading
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import BaseModel, ValidationError

from src.agent.domain.ports import Clock, ToolPort
from src.agent.domain.types import ToolCall, ToolOutcome


class Executor:
    """Validate one call, then run it until the remaining deadline."""

    def __init__(
        self,
        args_models: Mapping[str, type[BaseModel]],
        tools: ToolPort,
        clock: Clock,
        deadline: float,
    ) -> None:
        self._args_models = dict(args_models)
        self._tools = tools
        self._clock = clock
        self._deadline = deadline

    def execute(self, call: ToolCall) -> ToolOutcome:
        """Unknown tool, broken JSON, a bad field, a tool exception, or a timeout."""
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
        remaining = self._deadline - self._clock.now()
        if remaining <= 0:
            return _error("timed out")
        try:
            outcome = _call_with_timeout(
                lambda: self._tools.call(call.name, parsed.model_dump(), self._deadline),
                remaining,
            )
        except TimeoutError:
            return _error("timed out")
        except Exception as exc:
            message = str(exc).strip() or exc.__class__.__name__
            return _error(message)
        return outcome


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
