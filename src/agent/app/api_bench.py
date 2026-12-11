"""Offline-able gateway bench. Public API: `QUESTIONS`, `default_tag`, `run_api_bench`, `summarize`, `format_summary`.

Two passes of the same questions: cache off, then cache on. The first call is the
cold start and stays out of the main table. Writes `runs/<tag>/rows.json` and
`results/<tag>/REPORT.md`.
"""

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.adapters.llm_litellm import usd_cost
from src.agent.app.api import create_app, get_llm
from src.agent.app.api_bench_report import cache_section, cost_table, latency_table, merge_production_section, percentile
from src.agent.app.config import PRICE_AS_OF, PRICE_IN, PRICE_OUT
from src.agent.domain.trace import StepRecord, Trace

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
    """Counts model calls and keeps the usage each reply reported."""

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
            if isinstance(item, str) and self.ttft_ms is None:
                self.ttft_ms = int((time.perf_counter() - started) * 1000)
            yield item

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
    """Ask each question `repeat` times with the cache cold (flushed before each run), then warm."""
    app = create_app(
        environ={
            "REDIS_URL": "redis://127.0.0.1:6379/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "60",
            "API_RATE_WINDOW_SECONDS": "60",
        }
    )
    counter = _Calls(llm)
    app.dependency_overrides[get_llm] = lambda: counter
    rows: list[dict] = []
    with TestClient(app) as client:
        assert client.portal is not None
        client.portal.call(load_keys, app.state.redis, ["bench"])
        headers = {"Authorization": "Bearer bench"}
        passes = [(label, run) for label in ("off", "on") for run in range(1, repeat + 1)]
        for label, run in passes:
            if label == "off" and run > 1:
                client.portal.call(app.state.redis.flushall)
                client.portal.call(load_keys, app.state.redis, ["bench"])
            for index, question in enumerate(questions):
                before = counter.calls
                tokens_before = (counter.tokens_in, counter.tokens_out)
                model_before = counter.model_ms
                counter.ttft_ms = None
                started = time.perf_counter()
                response = client.post("/ask", json={"question": question}, headers=headers)
                rows.append(
                    {
                        "pass": label,
                        "run": run,
                        "question": question,
                        "ms": int((time.perf_counter() - started) * 1000),
                        "cold": label == "off" and run == 1 and index == 0,
                        "cached": counter.calls == before,
                        "model_calls": counter.calls - before,
                        "tokens_in": counter.tokens_in - tokens_before[0],
                        "tokens_out": counter.tokens_out - tokens_before[1],
                        "model_ms": (counter.model_ms - model_before) if counter.calls > before else None,
                        "ttft_ms": counter.ttft_ms,
                        "stop": response.json().get("stop"),
                        "status": response.status_code,
                    }
                )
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
    summary = summarize(kept)
    lines.extend(["", latency_table(rows), "", format_summary(summary)])
    if summary["cost_per_1000"] is not None:
        lines.extend(["", cost_table(chat_usd=summary["cost_per_1000"], price_date=PRICE_AS_OF)])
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
        repo_report.write_text(merge_production_section(prior, section), encoding="utf-8")


def _row_trace(row: dict) -> Trace:
    """A trace with the usage the model reported. Each model call adds one model step."""
    calls = row.get("model_calls", 0)
    steps = [
        StepRecord(index=i + 1, kind="model", name="llm", ms=row.get("model_ms") if i == 0 else None)
        for i in range(calls)
    ]
    return Trace(
        question=row["question"],
        answer=None,
        stop=row.get("stop") or "answer",
        seconds=row["ms"] / 1000,
        steps=steps,
        tokens_in=row.get("tokens_in", 0),
        tokens_out=row.get("tokens_out", 0),
        ttft_ms=row.get("ttft_ms"),
    )


def summarize(traces: list[Trace]) -> dict:
    """p50/p99 e2e and TTFT, stage p50, and cost per 1000 from the token prices."""
    e2e = [int(round(trace.seconds * 1000)) for trace in traces]
    ttft = [trace.ttft_ms for trace in traces if trace.ttft_ms is not None]
    model = [step.ms for trace in traces for step in trace.steps if step.kind == "model" and step.ms is not None]
    search = [call.search_ms for trace in traces for call in trace.tool_calls if call.search_ms is not None]
    rerank = [call.rerank_ms for trace in traces for call in trace.tool_calls if call.rerank_ms is not None]
    missing = sum(
        1
        for trace in traces
        if any(step.kind == "model" for step in trace.steps) and trace.tokens_in + trace.tokens_out == 0
    )
    tool = [
        call.ms - (call.search_ms or 0) - (call.rerank_ms or 0)
        for trace in traces
        for call in trace.tool_calls
    ]
    spent = sum(usd_cost(trace.tokens_in, trace.tokens_out, PRICE_IN, PRICE_OUT) for trace in traces)
    return {
        "e2e_p50": percentile(e2e, 50),
        "e2e_p99": percentile(e2e, 99),
        "ttft_p50": percentile(ttft, 50),
        "ttft_p99": percentile(ttft, 99),
        "stage_rows": [
            (name, percentile(values, 50) or 0)
            for name, values in (("search", search), ("rerank", rerank), ("model", model), ("tool", tool))
        ],
        "usage_missing": missing,
        "cost_per_1000": None if missing else ((spent / len(traces) * 1000) if traces else 0.0),
        "embed_rerank_usd": 0,
    }


def format_summary(summary: dict) -> str:
    """One report paragraph. Components other than chat are in `cost_table`."""
    if summary["ttft_p50"] is None:
        ttft = "TTFT n/a. "
    else:
        ttft = f"TTFT p50 {summary['ttft_p50']} ms, p99 {summary['ttft_p99']} ms. "
    if summary["cost_per_1000"] is None:
        cost = f"Cost per 1000: usage missing on {summary['usage_missing']} model run(s), no cost reported. "
    else:
        cost = (
            f"Cost per 1000: ${summary['cost_per_1000']:.4f} "
            f"at ${PRICE_IN}/${PRICE_OUT} per million tokens as of {PRICE_AS_OF}. "
        )
    return (
        f"e2e p50 {summary['e2e_p50']} ms, p99 {summary['e2e_p99']} ms; "
        + ttft
        + "Stages p50 ms: "
        + ", ".join(f"{name} {ms}" for name, ms in summary["stage_rows"])
        + ". "
        + cost
        .rstrip()
    )
