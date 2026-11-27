"""Diagnostics only. This is not the production path. `build_agent` does not apply this.

Public API: `diagnostics_tool_results`.

Decorate a bound `Executor.execute`. After the tool returns, an ok result
is parsed as JSON and checked against that tool's tool result. A mismatch
becomes status `schema_error` and text
`ERROR: unexpected format <tool>: <detail>`. A tool whose name is absent
from `tool_results`, and any result that is already not ok, is returned
unchanged. With this decorator absent, the tool text is returned unchanged.
"""

import functools
import json
from collections.abc import Callable, Mapping

from pydantic import BaseModel, ValidationError

from src.agent.domain.types import ToolCall, ToolOutcome


def diagnostics_tool_results(
    tool_results: Mapping[str, type[BaseModel]],
) -> Callable[[Callable[[ToolCall], ToolOutcome | None]], Callable[[ToolCall], ToolOutcome]]:
    """Diagnostics only. `build_agent` does not apply this.

    Decorate a bound `Executor.execute`. After the tool returns, an ok result
    is parsed as JSON and checked against that tool's tool result. A mismatch
    becomes status `schema_error` and text
    `ERROR: unexpected format <tool>: <detail>`. A tool whose name is absent
    from `tool_results`, and any result that is already not ok, is returned
    unchanged. With this decorator absent, the tool text is returned unchanged.
    """
    models = dict(tool_results)

    def decorate(
        execute: Callable[[ToolCall], ToolOutcome | None],
    ) -> Callable[[ToolCall], ToolOutcome]:
        @functools.wraps(execute)
        def wrapper(call: ToolCall) -> ToolOutcome:
            return _match_result(models, call.name, execute(call))

        return wrapper

    return decorate


def _match_result(
    tool_results: Mapping[str, type[BaseModel]],
    name: str,
    outcome: ToolOutcome | None,
) -> ToolOutcome:
    """Keep a broken success from reaching the model as `None` or empty text."""
    if not isinstance(outcome, ToolOutcome):
        return _schema(name, "missing field 'result'")
    model = tool_results.get(name)
    if model is None or outcome.status != "ok":
        return outcome
    text = outcome.text
    if text is None or not text.strip() or text.strip() == "None":
        return _schema(name, "missing field 'result'")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return _schema(name, "result is not valid JSON")
    try:
        model.model_validate(payload)
    except ValidationError as exc:
        return _schema(name, _schema_detail(exc))
    return outcome


def _schema(name: str, detail: str) -> ToolOutcome:
    return ToolOutcome(text=f"ERROR: unexpected format {name}: {detail}", status="schema_error")


def _schema_detail(exc: ValidationError) -> str:
    missing: list[str] = []
    for item in exc.errors():
        if item.get("type") != "missing":
            continue
        loc = item.get("loc") or ()
        names = [str(part) for part in loc if not isinstance(part, int)]
        missing.append(".".join(names) if names else "result")
    if missing:
        return "; ".join(f"missing field '{field}'" for field in missing)
    return "result does not match the schema"
