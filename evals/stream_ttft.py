"""Client timings for live `POST /ask/stream`.

Public API: `parse_frame`, `observe`, `live_ttft_ms`, `provider_ttft_ms`,
`format_report`, `run_stream_ttft`.

The caller supplies the questions, the model name, and the route label.
Gateway TTFT is the client clock from the HTTP request to the first `draft_delta`.
First tool progress is the same clock to the first `tool_start`. A cache hit is one
`done` with `cached: true` and no `draft_delta`; it is not a TTFT sample.
Provider first-delta is read from the gateway log the server already writes
(`trace.ttft_ms`: model-call start to the first content chunk). It is not on the
SSE event and is not the client clock.
"""

from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

import httpx


def parse_frame(block: str) -> tuple[str, dict] | None:
    """One SSE frame. Comments (`: heartbeat`) are ignored."""
    kind = ""
    data: list[str] = []
    for line in block.splitlines():
        if not line or line.startswith(":"):
            continue
        if line.startswith("event:"):
            kind = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data.append(line.split(":", 1)[1].strip())
    if not kind:
        return None
    raw = "\n".join(data) if data else "{}"
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    return kind, payload


def observe(events: list[tuple[str, dict, int]]) -> dict:
    """Client timings from `(kind, payload, elapsed_ms)` frames.

    `elapsed_ms` is milliseconds after the HTTP request was sent. Cache hits
    keep `ttft_ms` empty even if a later caller stored a draft time.
    """
    ttft_ms = None
    tool_start_ms = None
    drafts = 0
    tool_starts = 0
    done: dict | None = None
    error: dict | None = None
    for kind, payload, elapsed in events:
        if kind == "draft_delta":
            drafts += 1
            if ttft_ms is None:
                ttft_ms = elapsed
        elif kind == "tool_start":
            tool_starts += 1
            if tool_start_ms is None:
                tool_start_ms = elapsed
        elif kind == "done":
            done = payload
        elif kind == "error":
            error = payload
    cached = bool(done is not None and done.get("cached") is True and drafts == 0)
    terminal = done if done is not None else error
    return {
        "cached": cached,
        "ttft_ms": None if cached else ttft_ms,
        "tool_start_ms": None if cached else tool_start_ms,
        "drafts": drafts,
        "tool_starts": tool_starts,
        "stop": None if terminal is None else terminal.get("stop"),
    }


def live_ttft_ms(rows: list[dict]) -> list[int]:
    """Gateway TTFT samples. Cache hits are left out."""
    samples: list[int] = []
    for row in rows:
        if row.get("cached"):
            continue
        value = row.get("ttft_ms")
        if isinstance(value, int):
            samples.append(value)
    return samples


def _samples(rows: list[dict], key: str) -> list[int]:
    samples: list[int] = []
    for row in rows:
        if row.get("cached"):
            continue
        value = row.get(key)
        if isinstance(value, int):
            samples.append(value)
    return samples


def median_ms(samples: list[int]) -> int | None:
    """Nearest-rank median. Empty stays None."""
    if not samples:
        return None
    ordered = sorted(samples)
    rank = math.ceil(0.5 * len(ordered))
    return ordered[min(len(ordered), max(rank, 1)) - 1]


def gateway_log_dir() -> Path:
    """Same directory the gateway writes (`evals/runs/gateway` or `GATEWAY_LOG_DIR`)."""
    raw = os.environ.get("GATEWAY_LOG_DIR", "").strip()
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parents[1] / "evals" / "runs" / "gateway"


def log_sizes(directory: Path) -> dict[str, int]:
    """Byte size of each `log_*.json`, so a later read sees only new lines."""
    if not directory.is_dir():
        return {}
    return {path.name: path.stat().st_size for path in directory.glob("log_*.json")}


def provider_ttft_ms(directory: Path, before: dict[str, int], question: str) -> int | None:
    """Model-side first content delta from log lines appended after `before`.

    Matches `trace.question` on lines appended after `before`. A null `ttft_ms` stays None.
    """
    matched: list[object] = []
    if not directory.is_dir():
        return None
    for path in sorted(directory.glob("log_*.json")):
        start = before.get(path.name, 0)
        size = path.stat().st_size
        if size <= start:
            continue
        with path.open("rb") as handle:
            handle.seek(start)
            extra = handle.read().decode("utf-8")
        for line in extra.splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            trace = row.get("trace")
            if isinstance(trace, dict) and trace.get("question") == question:
                matched.append(trace.get("ttft_ms"))
    if not matched:
        return None
    chosen = matched[-1]
    if isinstance(chosen, bool) or not isinstance(chosen, int):
        return None
    return chosen


def _cell(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None or value == "":
        return "unavailable"
    return str(value).replace("|", "\\|")


def format_report(*, tag: str, url: str, model: str, route: str, rows: list[dict]) -> str:
    """Markdown for one measurement. Live TTFT omits cache hits."""
    ttft = live_ttft_ms(rows)
    tools = _samples(rows, "tool_start_ms")
    provider = _samples(rows, "provider_first_delta_ms")
    hits = sum(1 for row in rows if row.get("cached"))
    lines = [
        f"# stream-ttft {tag}",
        "",
        f"Client timings for live `{route}` at `{url}`.",
        f"Model: `{model}`.",
        "",
        "Gateway TTFT is milliseconds from sending the HTTP request to the first client-visible `draft_delta`.",
        "First tool progress is milliseconds to the first client-visible `tool_start`. It is not TTFT.",
        "Provider first-delta is `trace.ttft_ms` from the gateway request log: time from the start of the model call that emitted text to that first content chunk. The SSE `done` event does not carry it.",
        "A cache hit is one `done` with `cached: true` and no `draft_delta`. Those rows are excluded from live TTFT.",
        "",
        f"Requests: {len(rows)}. Cache hits excluded from live TTFT: {hits}.",
        "",
        "| question | role | cached | ttft_ms | tool_start_ms | provider_first_delta_ms | stop |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {question} | {role} | {cached} | {ttft_ms} | {tool_start_ms} | {provider_first_delta_ms} | {stop} |".format(
                question=_cell(row.get("question")),
                role=_cell(row.get("role")),
                cached=_cell(row.get("cached")),
                ttft_ms=_cell(row.get("ttft_ms")),
                tool_start_ms=_cell(row.get("tool_start_ms")),
                provider_first_delta_ms=_cell(row.get("provider_first_delta_ms")),
                stop=_cell(row.get("stop")),
            )
        )
    lines.extend(
        [
            "",
            "## Live TTFT",
            "",
            _headline(ttft, "Cache hits excluded."),
            "",
            "## First tool progress",
            "",
            _headline(tools, "Not TTFT. Cache hits excluded."),
            "",
            "## Provider first-delta",
            "",
            _headline(
                provider,
                "Server log `trace.ttft_ms` only. Unavailable when that field was not written.",
            ),
            "",
        ]
    )
    return "\n".join(lines)


def _headline(samples: list[int], note: str) -> str:
    if not samples:
        return f"unavailable. {note}"
    values = ", ".join(str(item) for item in samples)
    return f"median {median_ms(samples)} ms (n={len(samples)}). Values: {values}. {note}"


def take_events(pending: str, chunk: bytes, elapsed: int) -> tuple[str, list[tuple[str, dict, int]]]:
    """Complete frames in one socket chunk. Each frame keeps that chunk's clock."""
    pending += chunk.decode("utf-8")
    events: list[tuple[str, dict, int]] = []
    while "\n\n" in pending:
        frame, pending = pending.split("\n\n", 1)
        parsed = parse_frame(frame)
        if parsed is None:
            continue
        events.append((parsed[0], parsed[1], elapsed))
    return pending, events


def _read_stream(url: str, token: str, question: str, timeout: float) -> list[tuple[str, dict, int]]:
    # urllib buffered the body, so tool_start and draft_delta shared one clock.
    started = time.perf_counter()
    events: list[tuple[str, dict, int]] = []
    pending = ""
    with httpx.Client(timeout=timeout) as client:
        with client.stream(
            "POST",
            url.rstrip("/") + "/ask/stream",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "text/event-stream",
            },
            json={"question": question},
        ) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                if not chunk:
                    continue
                elapsed = int((time.perf_counter() - started) * 1000)
                pending, found = take_events(pending, chunk, elapsed)
                events.extend(found)
                if any(kind in {"done", "error"} for kind, _payload, _elapsed in found):
                    return events
    return events


def _measure_one(
    *,
    url: str,
    token: str,
    question: str,
    role: str,
    timeout: float,
    log_dir: Path,
) -> dict:
    before = log_sizes(log_dir)
    row: dict = {
        "question": question,
        "role": role,
        "cached": False,
        "ttft_ms": None,
        "tool_start_ms": None,
        "provider_first_delta_ms": None,
        "stop": None,
        "drafts": 0,
        "tool_starts": 0,
        "http_status": None,
    }
    try:
        events = _read_stream(url, token, question, timeout)
    except httpx.HTTPStatusError as exc:
        row["http_status"] = exc.response.status_code
        row["stop"] = f"http {exc.response.status_code}"
        return row
    except (httpx.TransportError, httpx.TimeoutException) as exc:
        row["stop"] = type(exc).__name__
        return row
    row["http_status"] = 200
    row.update(observe(events))
    if row["cached"]:
        return row
    provider = None
    for _ in range(5):
        provider = provider_ttft_ms(log_dir, before, question)
        if provider is not None:
            break
        time.sleep(0.2)
    row["provider_first_delta_ms"] = provider
    return row


def _refuse_existing(tag: str, runs_dir: Path, results_dir: Path) -> None:
    occupied = [
        path
        for path in (
            runs_dir / tag / "rows.json",
            runs_dir / tag / "REPORT.md",
            results_dir / tag / "REPORT.md",
        )
        if path.exists()
    ]
    if occupied:
        listed = ", ".join(str(path) for path in occupied)
        raise SystemExit(f"tag {tag} already has {listed}")


def _caller_questions(questions: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(item.strip() for item in questions if item and item.strip())


def run_stream_ttft(
    *,
    tag: str,
    url: str,
    questions: tuple[str, ...],
    model: str,
    route: str,
    runs_dir: Path | None = None,
    results_dir: Path | None = None,
    timeout: float = 180.0,
) -> int:
    """Ask `questions`, then repeat the first one. Write the run report.

    `model` and `route` are labels from the caller. Returns 0 when a live TTFT was observed.
    """
    from dotenv import load_dotenv

    from src.agent.app.config import load_agent_config
    from src.config import ROOT

    asked = _caller_questions(questions)
    if not asked:
        raise SystemExit("no questions")
    model = model.strip()
    route = route.strip()
    if not model:
        raise SystemExit("model is missing")
    if not route:
        raise SystemExit("route is missing")
    load_dotenv(ROOT / ".env")
    token = os.environ.get("API_ADMIN_TOKEN", "").strip()
    if not token or token == "<REPLACE_ME>":
        raise SystemExit("API_ADMIN_TOKEN is missing")
    if load_agent_config().api_key is None:
        raise SystemExit("OPENROUTER_API_KEY is missing")
    runs = runs_dir or Path("evals/runs")
    results = results_dir or Path("results")
    _refuse_existing(tag, runs, results)
    plan = [("cold", question) for question in asked]
    plan.append(("repeat", asked[0]))
    log_dir = gateway_log_dir()
    rows = [
        _measure_one(
            url=url,
            token=token,
            question=question,
            role=role,
            timeout=timeout,
            log_dir=log_dir,
        )
        for role, question in plan
    ]
    report = format_report(tag=tag, url=url, model=model, route=route, rows=rows)
    run_dir = runs / tag
    run_dir.mkdir(parents=True, exist_ok=True)
    (results / tag).mkdir(parents=True, exist_ok=True)
    (run_dir / "rows.json").write_text(
        json.dumps(
            {"tag": tag, "route": route, "url": url, "model": model, "rows": rows},
            indent=2,
        ),
        encoding="utf-8",
    )
    (run_dir / "REPORT.md").write_text(report, encoding="utf-8")
    (results / tag / "REPORT.md").write_text(report, encoding="utf-8")
    print(report)
    print(f"runs: {run_dir / 'REPORT.md'}")
    print(f"results: {results / tag / 'REPORT.md'}")
    return 0 if live_ttft_ms(rows) else 1
