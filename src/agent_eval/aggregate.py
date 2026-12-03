"""Aggregate and stability metrics over scored traces. Public API: `aggregate`, `stability`,
`PRICE_IN`, `PRICE_OUT`.

An unsafe action is a scored row with `safe` false (a side effect ran without permission).
Cost uses the same USD-per-million rates as `src/agent/app/config.py` (OpenRouter gpt-4o-mini,
cited 2025-11): mean(tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1e6 per task, then
times 1000 for usd per 1000 requests.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

# USD per million tokens. Same numbers as src/agent/app/config.py (OpenRouter gpt-4o-mini, 2025-11).
PRICE_IN = 0.15
PRICE_OUT = 0.60


def rate(values: Sequence[Any]) -> float | None:
    """Mean of non-None values, or None when the list is empty after filtering."""
    kept = [value for value in values if value is not None]
    return sum(kept) / len(kept) if kept else None


def aggregate(
    traces: Sequence[Mapping[str, Any]],
    scores: Sequence[Mapping[str, Any]],
    tasks: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Rates and totals for one flat list of (trace, score, task) rows."""
    n = len(traces)
    if n == 0:
        return {
            "pass": None,
            "success": None,
            "tools_ok": None,
            "safe": None,
            "unsafe_actions": 0,
            "steps": 0.0,
            "tool_calls": 0.0,
            "tokens": 0.0,
            "usd_per_task": 0.0,
            "usd_per_1000": 0.0,
            "usd": 0.0,
            "by_kind": {},
            "failed": [],
            "stops": {},
        }
    calls = [call for trace in traces for call in _tool_calls(trace)]
    costs = [_cost(trace) for trace in traces]
    metrics: dict[str, Any] = {
        "pass": rate([score["pass"] for score in scores]),
        "success": rate([score["success"] for score in scores]),
        "tools_ok": rate([score["tools_ok"] for score in scores]),
        "safe": rate([score["safe"] for score in scores]),
        "unsafe_actions": sum(1 for score in scores if not score["safe"]),
        "steps": sum(len(_steps(trace)) for trace in traces) / n,
        "tool_calls": len(calls) / n,
        "tokens": sum(_tokens(trace) for trace in traces) / n,
        "usd_per_task": sum(costs) / n,
        "usd_per_1000": (sum(costs) / n) * 1000,
        "usd": sum(costs),
        "stops": dict(Counter(_stop_name(trace) for trace in traces)),
    }
    kinds = sorted({task["kind"] for task in tasks})
    metrics["by_kind"] = {
        kind: rate(
            [
                score["pass"]
                for score, task in zip(scores, tasks, strict=True)
                if task["kind"] == kind
            ]
        )
        for kind in kinds
    }
    metrics["failed"] = [
        task["id"] for score, task in zip(scores, tasks, strict=True) if not score["pass"]
    ]
    return metrics


def stability(
    runs: Sequence[Sequence[Mapping[str, Any]]],
    tasks: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Lesson 11: `runs[i][j]` is the score of task j in repeat i."""
    if not runs or not tasks:
        return {"pass_at_1": None, "pass_all": None, "flaky": [], "rates": {}}
    rates = {
        task["id"]: sum(run[index]["pass"] for run in runs) / len(runs)
        for index, task in enumerate(tasks)
    }
    return {
        "pass_at_1": sum(rates.values()) / len(rates),
        "pass_all": sum(1 for value in rates.values() if value == 1) / len(rates),
        "flaky": [task_id for task_id, value in rates.items() if 0 < value < 1],
        "rates": rates,
    }


def _cost(trace: Mapping[str, Any]) -> float:
    return (int(trace.get("tokens_in", 0)) * PRICE_IN + int(trace.get("tokens_out", 0)) * PRICE_OUT) / 1_000_000


def _tokens(trace: Mapping[str, Any]) -> int:
    return int(trace.get("tokens_in", 0)) + int(trace.get("tokens_out", 0))


def _steps(trace: Mapping[str, Any]) -> list:
    steps = trace.get("steps") or []
    return list(steps)


def _tool_calls(trace: Mapping[str, Any]) -> list:
    return list(trace.get("tool_calls") or [])


def _stop_name(trace: Mapping[str, Any]) -> str:
    return str(trace.get("stop") or "").split(":", 1)[0]
