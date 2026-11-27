"""Stop reasons for one run. Public API: `check_limits`, `repeat_blocked`.

A reason starts with the limit name. The first cap that has been reached wins,
in this order: steps, tokens, usd, request deadline, repeats.

Repeats compare the tool name plus the parsed arguments. Key order does not
matter. Exactly `max_repeats` calls are still allowed; one more stops.
`repeat_blocked` is that check for a call that has not run yet.
The deadline is `clock.now() - started_at` against `max_seconds`.
"""

import json
from typing import Any

from src.agent.domain.ports import Clock
from src.agent.domain.trace import ToolCallRecord, Trace
from src.agent.domain.types import Limits


def check_limits(trace: Trace, limits: Limits, clock: Clock, started_at: float) -> str | None:
    """None while the run is inside every cap."""
    if len(trace.steps) >= limits.max_steps:
        return "max_steps"
    if trace.tokens_in + trace.tokens_out >= limits.max_tokens:
        return "max_tokens"
    if trace.usd >= limits.max_usd:
        return "max_usd"
    if clock.now() - started_at >= limits.max_seconds:
        return "max_seconds"
    if _over_repeats(trace, limits.max_repeats):
        return "max_repeats"
    return None


def repeat_blocked(
    calls: list[ToolCallRecord],
    name: str,
    args: dict[str, Any],
    max_repeats: int,
) -> bool:
    """True when this tool and these parsed args have already run `max_repeats` times."""
    key = _repeat_key(name, args)
    seen = sum(1 for call in calls if _repeat_key(call.name, call.args) == key)
    return seen >= max_repeats


def _over_repeats(trace: Trace, max_repeats: int) -> bool:
    counts: dict[str, int] = {}
    for call in trace.tool_calls:
        key = _repeat_key(call.name, call.args)
        counts[key] = counts.get(key, 0) + 1
        if counts[key] > max_repeats:
            return True
    return False


def _repeat_key(name: str, args: dict[str, Any]) -> str:
    return name + "\n" + json.dumps(args, sort_keys=True, default=str)
