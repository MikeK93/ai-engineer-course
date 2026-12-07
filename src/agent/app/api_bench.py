"""Offline-able gateway bench. Public API: `QUESTIONS`, `default_tag`, `run_api_bench`.

Two passes of the same questions: cache off, then cache on. The first call is the
cold start and stays out of the main table. Writes `runs/<tag>/rows.json` and
`results/<tag>/REPORT.md`.
"""

import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app, get_llm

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
    def __init__(self, inner) -> None:
        self._inner = inner
        self.calls = 0

    async def achat(self, messages, specs):
        self.calls += 1
        return await self._inner.achat(messages, specs)


def run_api_bench(*, questions: tuple[str, ...], llm, tag: str, runs_dir: Path, results_dir: Path) -> None:
    """Ask each question with the cache cold, then again with it warm."""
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
        asyncio.run(load_keys(app.state.redis, ["bench"]))
        headers = {"Authorization": "Bearer bench"}
        for label in ("off", "on"):
            for index, question in enumerate(questions):
                before = counter.calls
                started = time.perf_counter()
                response = client.post("/v1/ask", json={"question": question}, headers=headers)
                rows.append(
                    {
                        "pass": label,
                        "question": question,
                        "ms": int((time.perf_counter() - started) * 1000),
                        "cold": label == "off" and index == 0,
                        "cached": counter.calls == before,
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
    out = results_dir / tag
    out.mkdir(parents=True, exist_ok=True)
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
