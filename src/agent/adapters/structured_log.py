"""One JSON line per gateway request. Public API: `log_request`, `log_rate_limited`.

The line carries the trace id, stages, token counts, cost, stop, and Golden Signals.
It does not carry the question or the answer.
"""

import json
import logging
from dataclasses import dataclass
from threading import Lock
from typing import Any

from src.agent.domain.trace import Trace

_log = logging.getLogger("agent.request")
_lock = Lock()
_counters: dict[str, float] = {
    "requests": 0,
    "errors_rate_limit": 0,
    "errors_guard_block": 0,
    "errors_provider": 0,
    "latency_e2e_ms_sum": 0.0,
    "latency_ttft_ms_sum": 0.0,
    "latency_ttft_count": 0,
}


@dataclass(frozen=True)
class AdmitContext:
    """Rate-limit and budget snapshot after a successful admit."""

    rate_limit_remaining: int
    budget_spent_usd: float
    budget_cap_usd: float


def metrics_snapshot() -> dict[str, Any]:
    """In-process counters for local demos (`GET /metrics`)."""
    with _lock:
        snap = dict(_counters)
    requests = int(snap["requests"])
    ttft_count = int(snap["latency_ttft_count"])
    latency: dict[str, Any] = {
        "e2e_ms_avg": (snap["latency_e2e_ms_sum"] / requests) if requests else None,
        "ttft_ms_avg": (snap["latency_ttft_ms_sum"] / ttft_count) if ttft_count else None,
    }
    traffic = {"requests": requests}
    errors = {
        "rate_limit": int(snap["errors_rate_limit"]),
        "guard_block": int(snap["errors_guard_block"]),
        "provider": int(snap["errors_provider"]),
    }
    return {
        "latency": latency,
        "traffic": traffic,
        "errors": errors,
        "saturation": {"note": "per-request headroom is on each log line"},
    }


def _budget_fraction(spent: float | None, cap: float | None) -> float | None:
    if spent is None or cap is None or cap <= 0:
        return None
    return spent / cap


def _golden_signals(
    *,
    e2e_ms: float | None,
    ttft_ms: int | None,
    rate_limit_remaining: int | None,
    budget_spent_usd: float | None,
    budget_cap_usd: float | None,
    rate_limit_error: int = 0,
    guard_block: int = 0,
    provider_error: int = 0,
) -> dict[str, Any]:
    return {
        "latency": {"e2e_ms": e2e_ms, "ttft_ms": ttft_ms},
        "traffic": 1,
        "errors": {
            "rate_limit": rate_limit_error,
            "guard_block": guard_block,
            "provider": provider_error,
        },
        "saturation": {
            "rate_limit_remaining": rate_limit_remaining,
            "budget_used_fraction": _budget_fraction(budget_spent_usd, budget_cap_usd),
        },
    }


def _record_counters(
    *,
    e2e_ms: float | None,
    ttft_ms: int | None,
    rate_limit_error: int,
    guard_block: int,
    provider_error: int,
) -> None:
    with _lock:
        _counters["requests"] += 1
        _counters["errors_rate_limit"] += rate_limit_error
        _counters["errors_guard_block"] += guard_block
        _counters["errors_provider"] += provider_error
        if e2e_ms is not None:
            _counters["latency_e2e_ms_sum"] += e2e_ms
        if ttft_ms is not None:
            _counters["latency_ttft_ms_sum"] += ttft_ms
            _counters["latency_ttft_count"] += 1


def _emit(payload: dict[str, Any]) -> None:
    _log.info(json.dumps(payload))


def log_rate_limited(
    *,
    trace_id: str,
    e2e_ms: float | None = None,
    admit: AdmitContext | None = None,
) -> None:
    """Log a denied request (429). No trace body."""
    ctx = admit or AdmitContext(0, 0.0, 0.0)
    signals = _golden_signals(
        e2e_ms=e2e_ms,
        ttft_ms=None,
        rate_limit_remaining=0,
        budget_spent_usd=ctx.budget_spent_usd,
        budget_cap_usd=ctx.budget_cap_usd,
        rate_limit_error=1,
    )
    _record_counters(
        e2e_ms=e2e_ms,
        ttft_ms=None,
        rate_limit_error=1,
        guard_block=0,
        provider_error=0,
    )
    _emit({"trace_id": trace_id, "stop": "rate_limited", "golden_signals": signals})


def log_request(
    trace: Trace,
    *,
    trace_id: str,
    e2e_ms: float | None = None,
    admit: AdmitContext | None = None,
) -> None:
    """Write one parseable line. `trace_id` is the request id."""
    stages: list[dict[str, Any]] = []
    for step in trace.steps:
        stage: dict[str, Any] = {"kind": step.kind, "name": step.name}
        if step.ms is not None:
            stage["ms"] = step.ms
        stages.append(stage)
    ctx = admit or AdmitContext(0, 0.0, 0.0)
    signals = _golden_signals(
        e2e_ms=e2e_ms,
        ttft_ms=trace.ttft_ms,
        rate_limit_remaining=ctx.rate_limit_remaining,
        budget_spent_usd=ctx.budget_spent_usd,
        budget_cap_usd=ctx.budget_cap_usd,
    )
    _record_counters(
        e2e_ms=e2e_ms,
        ttft_ms=trace.ttft_ms,
        rate_limit_error=0,
        guard_block=0,
        provider_error=0,
    )
    _emit(
        {
            "trace_id": trace_id,
            "stages": stages,
            "tokens": {"in": trace.tokens_in, "out": trace.tokens_out},
            "cost": trace.usd,
            "stop": trace.stop,
            "golden_signals": signals,
        }
    )