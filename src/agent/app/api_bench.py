"""Offline-able gateway bench. Public API: `QUESTIONS`, `default_tag`, `run_api_bench`, `summarize`, `format_summary`.

Two passes of the same questions: cache off, then cache on. The first call is the
cold start and stays out of the main table. Writes `runs/<tag>/rows.json` and
`results/<tag>/REPORT.md`.
"""

import json
import math
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash, load_keys
from src.agent.adapters.llm_litellm import usd_cost
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.app.api import create_app, get_llm
from src.agent.app.api_bench_report import cache_section, cost_section, hit_miss_section, merge_production_section
from src.agent.app.config import PRICE_IN, PRICE_OUT
from src.agent.domain.trace import StepRecord, ToolCallRecord, Trace
from src.agent.domain.user import User

QUESTIONS = (
    "What is the asking price?",
    "What is the in-place rent?",
    "What is the net operating income?",
    "What is the cap rate?",
    "What is the occupancy?",
    "What is the year built?",
    "What is the lot size?",
    "What is the building area?",
    "Who is the seller?",
    "What is the remaining lease term?",
    "What are the comparable sales?",
    "What is the price per square foot?",
    "What is the parking count?",
    "What is the zoning?",
    "What is the debt yield?",
    "What is the expense ratio?",
    "When does the largest lease expire?",
    "What is the vacancy?",
    "What is the going-in cap rate?",
    "What is the hold period?",
)


def default_tag() -> str:
    """`api-bench-<UTC timestamp>`."""
    return "api-bench-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class _Calls:
    """Counts model calls and keeps the usage each reply reported.

    `ttft_ms` is the first content delta on `astream`, same definition as the loop.
    """

    def __init__(self, inner) -> None:
        self._inner = inner
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.model_ms = 0
        self.ttft_ms: int | None = None
        if hasattr(inner, "astream"):
            self.astream = self._astream

    async def _astream(self, messages, specs):
        started = time.perf_counter()
        async for item in self._inner.astream(messages, specs):
            if isinstance(item, str):
                if self.ttft_ms is None:
                    self.ttft_ms = int((time.perf_counter() - started) * 1000)
            else:
                self.calls += 1
                self.tokens_in += getattr(item, "tokens_in", 0)
                self.tokens_out += getattr(item, "tokens_out", 0)
            yield item
        self.model_ms += int((time.perf_counter() - started) * 1000)

    async def achat(self, messages, specs):
        self.calls += 1
        started = time.perf_counter()
        reply = await self._inner.achat(messages, specs)
        self.model_ms += int((time.perf_counter() - started) * 1000)
        self.tokens_in += reply.tokens_in
        self.tokens_out += reply.tokens_out
        return reply


def run_api_bench(
    *,
    questions: tuple[str, ...],
    llm,
    tag: str,
    runs_dir: Path,
    results_dir: Path,
    repo_report: Path | None = None,
    repeat: int = 1,
) -> None:
    """Ask each question with the cache cold, then again with it warm.

    `repeat` runs the question set that many times in each mode. The first
    request is the cold row and stays out of the hit and miss percentiles.
    """
    if repeat < 1:
        raise ValueError("repeat must be at least 1")
    app = create_app(
        environ={
            "REDIS_URL": "redis://127.0.0.1:6379/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": str(max(60, len(questions) * 2 * repeat + 5)),
            "API_RATE_WINDOW_SECONDS": "60",
            "USER_DB": str(runs_dir / tag / "users.sqlite"),
        }
    )
    counter = _Calls(llm)
    app.dependency_overrides[get_llm] = lambda: counter
    rows: list[dict] = []
    captured: list[Trace] = []
    from src.agent.app.http.endpoints import ask as ask_endpoint

    original_log = ask_endpoint.log_request

    def _spy(trace: Trace, **kwargs):
        captured.append(trace)
        return original_log(trace, **kwargs)

    ask_endpoint.log_request = _spy
    try:
        with TestClient(app) as client:
            assert client.portal is not None
            client.portal.call(load_keys, app.state.redis, ["bench"])
            investor_id = uuid.uuid4().hex
            app.state.user_store.save(
                User(
                    id=investor_id,
                    username=f"bench-{investor_id[:12]}",
                    password_salt="ab" * 16,
                    password_hash="cd" * 32,
                    role="Investor",
                    key_hash=key_hash("bench"),
                )
            )
            client.cookies.set(ACCOUNT_COOKIE, seal(investor_id, app.state.account_secret))
            headers = {"Authorization": "Bearer bench"}
            for label in ("off", "on"):
                for rep in range(repeat):
                    if label == "off" and rep:
                        client.portal.call(_clear_response_cache, app.state.redis)
                    for index, question in enumerate(questions):
                        before = counter.calls
                        tokens_before = (counter.tokens_in, counter.tokens_out)
                        model_before = counter.model_ms
                        seen = len(captured)
                        counter.ttft_ms = None
                        started = time.perf_counter()
                        response = client.post("/ask", json={"question": question}, headers=headers)
                        logged = captured[-1] if len(captured) > seen else None
                        model_ms = None if counter.calls == before else counter.model_ms - model_before
                        tool_stages: list[dict] = []
                        ttft_ms = counter.ttft_ms
                        if logged is not None and counter.calls > before:
                            traced_model, traced_ttft, tool_stages = _logged_stages(logged)
                            if traced_model is not None:
                                model_ms = traced_model
                            if ttft_ms is None:
                                ttft_ms = traced_ttft
                        rows.append(
                            {
                                "pass": label,
                                "question": question,
                                "ms": int((time.perf_counter() - started) * 1000),
                                "cold": label == "off" and rep == 0 and index == 0,
                                "cached": counter.calls == before,
                                "model_calls": counter.calls - before,
                                "tokens_in": counter.tokens_in - tokens_before[0],
                                "tokens_out": counter.tokens_out - tokens_before[1],
                                "model_ms": model_ms,
                                "ttft_ms": ttft_ms,
                                "tool_stages": tool_stages,
                                "stop": response.json().get("stop"),
                                "status": response.status_code,
                            }
                        )
    finally:
        ask_endpoint.log_request = original_log
    run_dir = runs_dir / tag
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
    lines = [
        f"# api-bench {tag}",
        "",
        "Cold start excluded from the main table.",
        "",
        "| pass | question | ms |",
        "| --- | --- | --- |",
    ]
    lines.extend(
        f"| {row['pass']} | {row['question']} | {row['ms']} |" for row in rows if not row["cold"]
    )
    kept = [_row_trace(row) for row in rows if not row["cold"]]
    lines.extend(["", format_summary(summarize(kept))])
    cold_ms = next((int(row["ms"]) for row in rows if row["cold"]), 0)
    miss_ms = [int(row["ms"]) for row in rows if not row["cold"] and not row["cached"]]
    hit_ms = [int(row["ms"]) for row in rows if not row["cold"] and row["cached"]]
    split = hit_miss_section(
        cold_ms,
        _percentile(miss_ms, 50),
        _percentile(miss_ms, 99),
        _percentile(hit_ms, 50),
        _percentile(hit_ms, 99),
    )
    lines.extend(["", split])
    off = [float(row["ms"]) for row in rows if row["pass"] == "off" and not row["cold"]]
    on = [float(row["ms"]) for row in rows if row["pass"] == "on"]
    section = ""
    if off and on:
        section = cache_section(off, on)
        lines.extend(["", section])
    out = results_dir / tag
    out.mkdir(parents=True, exist_ok=True)
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if section and repo_report is not None:
        prior = repo_report.read_text(encoding="utf-8") if repo_report.is_file() else ""
        repo_report.write_text(merge_production_section(prior, section + "\n" + split), encoding="utf-8")


async def _clear_response_cache(redis) -> None:
    """Drop cached answers so another cache-off pass measures misses again."""
    keys = [key async for key in redis.scan_iter(match="resp:*")]
    if keys:
        await redis.delete(*keys)


def _logged_stages(trace: Trace) -> tuple[int | None, int | None, list[dict]]:
    """Model total, TTFT, and tool timings copied off the trace the ask handler logged."""
    model = [step.ms for step in trace.steps if step.kind == "model" and step.ms is not None]
    tools = [
        {"name": call.name, "ms": call.ms, "search_ms": call.search_ms, "rerank_ms": call.rerank_ms}
        for call in trace.tool_calls
    ]
    return (sum(model) if model else None, trace.ttft_ms, tools)


def _row_trace(row: dict) -> Trace:
    """A trace with the usage and stage timings the run recorded."""
    calls = row.get("model_calls", 0)
    model_ms = row.get("model_ms")
    steps = [
        StepRecord(index=i + 1, kind="model", name="llm", ms=model_ms if i == 0 else None)
        for i in range(calls)
    ]
    tool_calls = [
        ToolCallRecord(
            step=index,
            name=str(call.get("name") or "tool"),
            args={},
            status="ok",
            ms=int(call.get("ms") or 0),
            result="",
            search_ms=call.get("search_ms"),
            rerank_ms=call.get("rerank_ms"),
        )
        for index, call in enumerate(row.get("tool_stages") or [], start=1)
    ]
    return Trace(
        question=row["question"],
        answer=None,
        stop=row.get("stop") or "answer",
        seconds=row["ms"] / 1000,
        steps=steps,
        tool_calls=tool_calls,
        tokens_in=row.get("tokens_in", 0),
        tokens_out=row.get("tokens_out", 0),
        ttft_ms=row.get("ttft_ms"),
    )


def _percentile(values: list[int], pct: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(pct / 100 * len(ordered)) - 1
    return ordered[max(0, index)]


def summarize(traces: list[Trace]) -> dict:
    """p50/p99 e2e and TTFT, stage p50, and cost per 1000 from the token prices."""
    e2e = [int(round(trace.seconds * 1000)) for trace in traces]
    ttft = [trace.ttft_ms for trace in traces if trace.ttft_ms is not None]
    model = [step.ms for trace in traces for step in trace.steps if step.kind == "model" and step.ms is not None]
    search = [call.search_ms for trace in traces for call in trace.tool_calls if call.search_ms is not None]
    rerank = [call.rerank_ms for trace in traces for call in trace.tool_calls if call.rerank_ms is not None]
    # shortcut: search_ms/rerank_ms are only present when the trace stored them, copy them in the loop when a live stage split is required
    tool = [
        max(0, call.ms - (call.search_ms or 0) - (call.rerank_ms or 0))
        for trace in traces
        for call in trace.tool_calls
    ]
    missing = sum(
        1
        for trace in traces
        if any(step.kind == "model" for step in trace.steps) and trace.tokens_in + trace.tokens_out == 0
    )
    spent = sum(usd_cost(trace.tokens_in, trace.tokens_out, PRICE_IN, PRICE_OUT) for trace in traces)
    return {
        "e2e_p50": _percentile(e2e, 50),
        "e2e_p99": _percentile(e2e, 99),
        "ttft_p50": _percentile(ttft, 50),
        "ttft_p99": _percentile(ttft, 99),
        "stages": {
            "model": _percentile(model, 50),
            "search": _percentile(search, 50),
            "rerank": _percentile(rerank, 50),
        },
        "stage_rows": [
            (name, _percentile(values, 50))
            for name, values in (("search", search), ("rerank", rerank), ("model", model), ("tool", tool))
        ],
        "usage_missing": missing,
        "cost_per_1000": None if missing else ((spent / len(traces) * 1000) if traces else 0.0),
        "embed_rerank_usd": 0,
    }


def _stage_cell(ms: int | None) -> str:
    """Absent timings stay n/a. A measured 0 stays 0."""
    return "n/a" if ms is None else str(ms)


def format_summary(summary: dict) -> str:
    """One report paragraph. Each cost component is labelled, including zeros."""
    if summary["ttft_p50"] is None:
        ttft = "TTFT n/a. "
    else:
        ttft = f"TTFT p50 {summary['ttft_p50']} ms, p99 {summary['ttft_p99']} ms. "
    # shortcut: embed, rerank, and judge spend are not on the trace, pass measured USD when a run records it
    cost = cost_section(
        model=summary["cost_per_1000"],
        embeddings=0.0,
        rerank=0.0,
        judge=0.0,
        missing=summary["usage_missing"],
    )
    stages = ", ".join(f"{name} {_stage_cell(ms)}" for name, ms in summary["stage_rows"])
    live_gap = summary["ttft_p50"] is None or any(
        name in ("search", "rerank") and ms is None for name, ms in summary["stage_rows"]
    )
    limit = ""
    if live_gap:
        limit = (
            "TTFT and search/rerank are n/a: this bench does not stream "
            "and does not record those stage times. "
        )
    return (
        f"e2e p50 {summary['e2e_p50']} ms, p99 {summary['e2e_p99']} ms; "
        + ttft
        + f"Stages p50 ms: {stages}. "
        + limit
        + cost
    )
