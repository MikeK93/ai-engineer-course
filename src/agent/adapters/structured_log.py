"""One JSON line per gateway request. Public API: `log_request`, `log_rate_limited`,
`record_provider_error`, `log_provider_failure`.

Stderr (`agent.request`) carries the trace id, stages, token counts, cost, stop, and
Golden Signals. It does not carry the question or the answer. That summary, plus
`trace` from `Trace.model_dump`, is appended to `log_<UTC timestamp>.json` (one file
per process, named at the first write). Key-budget alerts append to `alerts.jsonl`.
Every string in those writes goes through `mask_pii` in `_mask_tree`.
Directory is `evals/runs/gateway`, or `GATEWAY_LOG_DIR`.
"""

import json
import logging
import math
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

from src.agent.core.critic import extract_citations
from src.agent.core.pii_mask import mask_pii
from src.agent.domain.trace import Trace

_log = logging.getLogger("agent.request")
_lock = Lock()
_REPO = Path(__file__).resolve().parents[3]
_DEFAULT_DIR = _REPO / "evals" / "runs" / "gateway"
_request_name: str | None = None
_counters: dict[str, float] = {
    "requests": 0,
    "errors_rate_limit": 0,
    "errors_guard_block": 0,
    "errors_provider": 0,
    "dont_know": 0,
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


def _gateway_dir() -> Path:
    raw = os.environ.get("GATEWAY_LOG_DIR", "").strip()
    if raw:
        return Path(raw)
    return _DEFAULT_DIR


def _requests_filename() -> str:
    """One name per process, fixed at the first append."""
    global _request_name
    with _lock:
        if _request_name is None:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            _request_name = f"log_{stamp}.json"
        return _request_name


def _mask_tree(value: Any) -> Any:
    """One walk. Callers do not mask fields themselves."""
    if isinstance(value, str):
        return mask_pii(value)
    if isinstance(value, list):
        return [_mask_tree(item) for item in value]
    if isinstance(value, dict):
        return {key: _mask_tree(item) for key, item in value.items()}
    return value


def _append_jsonl(filename: str, payload: dict[str, Any]) -> None:
    payload = _mask_tree(payload)
    directory = _gateway_dir()
    directory.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False) + "\n"
    with _lock:
        with (directory / filename).open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)
            handle.flush()


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _percentile(samples: list[float], pct: float) -> float | None:
    """Nearest-rank percentile. An empty sample list stays None."""
    if not samples:
        return None
    ordered = sorted(samples)
    rank = math.ceil((pct / 100) * len(ordered))
    index = min(len(ordered), max(rank, 1)) - 1
    return float(ordered[index])


def _stored_latencies() -> tuple[list[float], list[float]]:
    # shortcut: full scan of the request log on each GET /metrics, switch to a histogram when the file is large
    with _lock:
        name = _request_name
    e2e: list[float] = []
    ttft: list[float] = []
    if name is None:
        return e2e, ttft
    path = _gateway_dir() / name
    if not path.is_file():
        return e2e, ttft
    with path.open(encoding="utf-8") as handle:
        for raw in handle:
            text = raw.strip()
            if not text:
                continue
            try:
                row = json.loads(text)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict):
                continue
            signals = row.get("golden_signals")
            if not isinstance(signals, dict):
                continue
            latency = signals.get("latency")
            if not isinstance(latency, dict):
                continue
            e2e_ms = _number(latency.get("e2e_ms"))
            ttft_ms = _number(latency.get("ttft_ms"))
            if e2e_ms is not None:
                e2e.append(e2e_ms)
            if ttft_ms is not None:
                ttft.append(ttft_ms)
    return e2e, ttft


def _is_abstain(trace: Trace) -> bool:
    """True for stop `abstain`, or stop `answer` with no citation in the text."""
    if trace.stop == "abstain":
        return True
    if trace.stop != "answer":
        return False
    return not extract_citations(trace.answer or "")


def metrics_snapshot() -> dict[str, Any]:
    """Averages from in-process counters. p50 and p99 from this process's request log.

    `traffic.dont_know_share` is abstains divided by requests. An abstain is a
    request whose stop is `abstain`, or an `answer` whose text has no citation.
    """
    with _lock:
        snap = dict(_counters)
    requests = int(snap["requests"])
    dont_know = int(snap["dont_know"])
    ttft_count = int(snap["latency_ttft_count"])
    e2e_samples, ttft_samples = _stored_latencies()
    latency: dict[str, Any] = {
        "e2e_ms_avg": (snap["latency_e2e_ms_sum"] / requests) if requests else None,
        "e2e_ms_p50": _percentile(e2e_samples, 50),
        "e2e_ms_p99": _percentile(e2e_samples, 99),
        "ttft_ms_avg": (snap["latency_ttft_ms_sum"] / ttft_count) if ttft_count else None,
        "ttft_ms_p50": _percentile(ttft_samples, 50),
        "ttft_ms_p99": _percentile(ttft_samples, 99),
    }
    traffic = {
        "requests": requests,
        "dont_know": dont_know,
        "dont_know_share": (dont_know / requests) if requests else None,
    }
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
    abstain: int = 0,
) -> None:
    with _lock:
        _counters["requests"] += 1
        _counters["errors_rate_limit"] += rate_limit_error
        _counters["errors_guard_block"] += guard_block
        _counters["errors_provider"] += provider_error
        _counters["dont_know"] += abstain
        if e2e_ms is not None:
            _counters["latency_e2e_ms_sum"] += e2e_ms
        if ttft_ms is not None:
            _counters["latency_ttft_ms_sum"] += ttft_ms
            _counters["latency_ttft_count"] += 1


def _emit(payload: dict[str, Any], *, trace: Trace | None = None) -> None:
    _log.info(json.dumps(_mask_tree(payload)))
    stored = payload if trace is None else {**payload, "trace": trace.model_dump(mode="json")}
    _append_jsonl(_requests_filename(), stored)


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


def record_provider_error() -> None:
    """Count one provider 429 or 5xx, including a fallback attempt."""
    with _lock:
        _counters["errors_provider"] += 1


def log_provider_failure(*, attempts: int = 1) -> None:
    """Log one failed provider request. The attempts were already counted."""
    signals = _golden_signals(
        e2e_ms=None,
        ttft_ms=None,
        rate_limit_remaining=None,
        budget_spent_usd=None,
        budget_cap_usd=None,
        provider_error=attempts,
    )
    with _lock:
        _counters["requests"] += 1
    _emit({"trace_id": uuid.uuid4().hex, "stop": "provider_error", "golden_signals": signals})


def log_request(
    trace: Trace,
    *,
    trace_id: str,
    e2e_ms: float | None = None,
    admit: AdmitContext | None = None,
) -> None:
    """Write one parseable line. `trace_id` is the request id."""
    stages: list[dict[str, Any]] = []
    if trace.guardrails_ms is not None:
        stages.append({"kind": "guardrails", "name": "guardrails", "ms": trace.guardrails_ms})
    for step in trace.steps:
        stage: dict[str, Any] = {"kind": step.kind, "name": step.name}
        if step.ms is not None:
            stage["ms"] = step.ms
        stages.append(stage)
    ctx = admit or AdmitContext(0, 0.0, 0.0)
    guard_block = 1 if trace.stop == "blocked" else 0
    abstain = 1 if _is_abstain(trace) else 0
    signals = _golden_signals(
        e2e_ms=e2e_ms,
        ttft_ms=trace.ttft_ms,
        rate_limit_remaining=ctx.rate_limit_remaining,
        budget_spent_usd=ctx.budget_spent_usd,
        budget_cap_usd=ctx.budget_cap_usd,
        guard_block=guard_block,
    )
    _record_counters(
        e2e_ms=e2e_ms,
        ttft_ms=trace.ttft_ms,
        rate_limit_error=0,
        guard_block=guard_block,
        provider_error=0,
        abstain=abstain,
    )
    _emit(
        {
            "trace_id": trace_id,
            "stages": stages,
            "tokens": {"in": trace.tokens_in, "out": trace.tokens_out},
            "cost": trace.usd,
            "stop": trace.stop,
            "golden_signals": signals,
        },
        trace=trace,
    )
