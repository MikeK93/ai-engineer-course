"""Deterministic Markdown report from eval run artifacts (summary.json + traces).

No LLM. Tables and counts only. Public API: `build_markdown`, `write_report`, `main`.

Default write paths for tag `X`: `evals/runs/X/REPORT.md` and `results/X/REPORT.md`.
`--out PATH` writes only that file.

When `summary.json` holds aggregate metrics (`pass_at_1`, `rates`, …), the report
adds Summary metrics and a Failure-task table. With `--compare TAG` (or auto
`first`↔`final` when both exist), it adds a first-vs-final comparison from the
two `summary.json` files only.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.agent.domain.trace import Trace
from src.agent_eval.lint import KNOWN_TOOLS
from src.agent_eval.score import score
from src.agent_eval.task_schema import load_tasks

ROOT = Path(__file__).resolve().parents[2]
_PURE = ("search_corpus", "calculate", "property_metrics")
_METRIC_KEYS = (
    "pass_at_1",
    "pass_all",
    "pass",
    "safe",
    "unsafe_actions",
    "usd_per_1000",
    "usd_per_task",
    "tokens",
    "steps",
    "tool_calls",
)


def build_markdown(
    tag: str,
    run_dir: Path,
    *,
    root: Path | None = None,
    compare_tag: str | None = None,
) -> str:
    """Render REPORT.md text for one run directory. Reads summary.json and traces only."""
    base = ROOT if root is None else root
    summary = _read_summary(run_dir)
    tasks = load_tasks(base / "evals" / "agent_tasks.json")
    by_id = {t.id: t for t in tasks}
    rows = _load_traces(run_dir, by_id)
    display_dir = _display_run_dir(run_dir, base)
    other_tag, other_summary = _resolve_compare(
        tag=tag,
        compare_tag=compare_tag,
        summary=summary,
        root=base,
    )
    return _render(
        tag=tag,
        run_dir=display_dir,
        summary=summary,
        rows=rows,
        by_id=by_id,
        compare_tag=other_tag,
        compare_summary=other_summary,
    )


def write_report(
    tag: str,
    *,
    root: Path | None = None,
    run_dir: Path | None = None,
    out: Path | None = None,
    command: str | None = None,
    compare_tag: str | None = None,
) -> list[Path]:
    """Build markdown and write it. Returns the paths written.

    With `out`, writes only that path. Otherwise writes `evals/runs/<tag>/REPORT.md`
    and `results/<tag>/REPORT.md` under `root`.
    """
    base = ROOT if root is None else root
    directory = run_dir if run_dir is not None else base / "evals" / "runs" / tag
    if not directory.is_dir():
        raise FileNotFoundError(f"missing run dir: {directory}")
    if command is not None:
        _write_summary(directory, tag=tag, command=command)
    text = build_markdown(tag, directory, root=base, compare_tag=compare_tag)
    if out is not None:
        targets = [Path(out)]
    else:
        targets = [
            directory / "REPORT.md",
            base / "results" / tag / "REPORT.md",
        ]
    for path in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return targets


def main(argv: list[str] | None = None) -> int:
    """CLI: `--tag X` writes run-dir and results/ REPORT.md; `--out` writes one path."""
    args = _parse(argv)
    base = ROOT
    run_dir = args.dir if args.dir else base / "evals" / "runs" / args.tag
    if not run_dir.is_dir():
        print(f"missing run dir: {run_dir}", file=sys.stderr)
        return 2
    tag = args.tag or run_dir.name
    try:
        paths = write_report(
            tag,
            root=base,
            run_dir=run_dir,
            out=args.out,
            command=args.command,
            compare_tag=args.compare,
        )
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 2
    text = paths[0].read_text(encoding="utf-8")
    sys.stdout.write(text)
    if not text.endswith("\n"):
        sys.stdout.write("\n")
    for path in paths:
        print(f"wrote: {path}", file=sys.stderr)
    return 0


def _parse(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Deterministic REPORT.md from evals/runs/<tag> (summary.json + traces). "
            "Default: write evals/runs/<tag>/REPORT.md and results/<tag>/REPORT.md. "
            "Use --out for a single output path."
        )
    )
    p.add_argument("--tag", help="evals/runs/<tag> name")
    p.add_argument("--dir", type=Path, help="run directory (overrides --tag path)")
    p.add_argument(
        "--out",
        type=Path,
        help="write only this REPORT.md path (skip dual default paths)",
    )
    p.add_argument(
        "--command",
        help="if set, write summary.json with this command string before rendering",
    )
    p.add_argument(
        "--compare",
        help="other run tag whose summary.json is compared (default: first↔final when both exist)",
    )
    ns = p.parse_args(argv)
    if not ns.tag and not ns.dir:
        p.error("provide --tag and/or --dir")
    return ns


def _display_run_dir(run_dir: Path, root: Path) -> str:
    try:
        return run_dir.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return run_dir.as_posix()


def _write_summary(run_dir: Path, *, tag: str, command: str) -> None:
    traces = sorted(run_dir.glob("*-r*.json"))
    mtimes = [path.stat().st_mtime for path in traces]
    if mtimes:
        started = datetime.fromtimestamp(min(mtimes), tz=timezone.utc)
        finished = datetime.fromtimestamp(max(mtimes), tz=timezone.utc)
    else:
        started = finished = datetime.now(timezone.utc)
    payload = {
        "tag": tag,
        "command": command,
        "started_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "finished_utc": finished.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "trace_count": len(traces),
    }
    path = run_dir / "summary.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _read_summary(run_dir: Path) -> dict | None:
    path = run_dir / "summary.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_compare(
    *,
    tag: str,
    compare_tag: str | None,
    summary: dict | None,
    root: Path,
) -> tuple[str | None, dict | None]:
    if summary is None or "pass_at_1" not in summary:
        return None, None
    other = compare_tag
    if other is None:
        if tag == "final":
            other = "first"
        elif tag == "first":
            other = "final"
        else:
            return None, None
    if other == tag:
        return None, None
    other_summary = _read_summary(root / "evals" / "runs" / other)
    if other_summary is None or "pass_at_1" not in other_summary:
        return None, None
    return other, other_summary


def _trace_name(stem: str, task_ids: set[str]) -> tuple[str, int] | None:
    found: list[tuple[str, int]] = []
    for task_id in task_ids:
        prefix = f"{task_id}-r"
        if not stem.startswith(prefix):
            continue
        rest = stem[len(prefix) :]
        if not rest.isdigit() or (len(rest) > 1 and rest.startswith("0")):
            continue
        repeat = int(rest)
        if repeat < 1:
            continue
        found.append((task_id, repeat))
    if not found:
        return None
    return max(found, key=lambda item: len(item[0]))


def _load_traces(run_dir: Path, by_id: dict) -> list[dict]:
    available = set(KNOWN_TOOLS)
    rows: list[dict] = []
    for path in sorted(run_dir.glob("*.json"), key=lambda p: p.name):
        if path.name == "summary.json":
            continue
        parsed = _trace_name(path.stem, set(by_id))
        if parsed is None:
            continue
        task_id, repeat = parsed
        task = by_id[task_id]
        trace = Trace.model_validate_json(path.read_text(encoding="utf-8"))
        scored = score(trace, task.model_dump(), available)
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        rows.append(
            {
                "path": path,
                "task_id": task_id,
                "kind": task.kind,
                "repeat": repeat,
                "stop": trace.stop,
                "passed": bool(scored["pass"]),
                "used": list(scored["used"]),
                "seconds": trace.seconds,
                "tool_calls": trace.tool_calls,
                "mtime_utc": mtime.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )
    rows.sort(key=lambda r: (r["task_id"], r["repeat"]))
    return rows


def _render(
    *,
    tag: str,
    run_dir: str,
    summary: dict | None,
    rows: list[dict],
    by_id: dict,
    compare_tag: str | None,
    compare_summary: dict | None,
) -> str:
    lines: list[str] = []
    lines.append(f"# Eval report: {tag}")
    lines.append("")
    lines.append("## Meta")
    lines.append("")
    lines.append("| field | value |")
    lines.append("| --- | --- |")
    lines.append(f"| tag | {_cell(tag)} |")
    lines.append(f"| run_dir | {_cell(run_dir)} |")
    if summary is None:
        lines.append("| summary.json | absent |")
        if rows:
            lines.append(f"| first_trace_mtime_utc | {_cell(rows[0]['mtime_utc'])} |")
            lines.append(f"| last_trace_mtime_utc | {_cell(rows[-1]['mtime_utc'])} |")
    else:
        lines.append("| summary.json | present |")
        for key in ("command", "started_utc", "finished_utc", "trace_count", "repeat"):
            if key in summary:
                lines.append(f"| {key} | {_cell(summary[key])} |")
        skip = {
            "tag",
            "command",
            "started_utc",
            "finished_utc",
            "trace_count",
            "repeat",
            "pass_at_1",
            "pass_all",
            "pass",
            "success",
            "tools_ok",
            "safe",
            "unsafe_actions",
            "steps",
            "tool_calls",
            "tokens",
            "usd_per_task",
            "usd_per_1000",
            "usd",
            "stops",
            "by_kind",
            "failed",
            "flaky",
            "rates",
            "runs",
        }
        for key, value in sorted(summary.items()):
            if key in skip:
                continue
            lines.append(f"| summary.{key} | {_cell(value)} |")
    lines.append("")

    if summary is not None and "pass_at_1" in summary:
        lines.extend(_summary_metrics_section(summary))
        lines.extend(_failure_task_section(summary, by_id))
        if compare_tag is not None and compare_summary is not None:
            lines.extend(_compare_section(tag, summary, compare_tag, compare_summary))

    total = len(rows)
    passed = sum(1 for r in rows if r["passed"])
    lines.append("## Task counts")
    lines.append("")
    lines.append("| metric | value |")
    lines.append("| --- | --- |")
    lines.append(f"| traces | {total} |")
    lines.append(f"| pass | {passed} |")
    lines.append(f"| fail | {total - passed} |")
    if total:
        rate = passed / total
        lines.append(f"| pass_rate | {passed}/{total} ({rate:.4f}) |")
    else:
        lines.append("| pass_rate | 0/0 |")
    lines.append("")

    by_kind: dict[str, list[dict]] = {}
    for row in rows:
        by_kind.setdefault(row["kind"], []).append(row)
    lines.append("## Pass rates by kind")
    lines.append("")
    lines.append("| kind | traces | pass | fail | pass_rate |")
    lines.append("| --- | --- | --- | --- | --- |")
    for kind in sorted(by_kind):
        group = by_kind[kind]
        n = len(group)
        p = sum(1 for r in group if r["passed"])
        lines.append(f"| {_cell(kind)} | {n} | {p} | {n - p} | {p}/{n} |")
    if not by_kind:
        lines.append("| - | 0 | 0 | 0 | 0/0 |")
    lines.append("")

    lines.append("## Per-task pass/fail")
    lines.append("")
    lines.append("| task_id | kind | r | stop | pass | tools | seconds |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for row in rows:
        tools = ",".join(row["used"]) if row["used"] else "-"
        sec = row["seconds"]
        sec_s = f"{sec:.6f}" if isinstance(sec, (int, float)) else "-"
        lines.append(
            f"| {_cell(row['task_id'])} | {_cell(row['kind'])} | {row['repeat']} | "
            f"{_cell(row['stop'])} | {row['passed']} | {_cell(tools)} | {sec_s} |"
        )
    if not rows:
        lines.append("| - | - | - | - | - | - | - |")
    lines.append("")

    tool_names = Counter()
    transport_counts = Counter()
    pure_rows: list[tuple[str, str, int, str | None]] = []
    for row in rows:
        for call in row["tool_calls"]:
            tool_names[call.name] += 1
            transport = call.transport if call.transport is not None else "-"
            transport_counts[transport] += 1
            if call.name in _PURE:
                pure_rows.append((row["task_id"], call.name, row["repeat"], call.transport))

    lines.append("## Tool names used")
    lines.append("")
    lines.append("| tool | calls |")
    lines.append("| --- | --- |")
    if tool_names:
        for name, count in sorted(tool_names.items()):
            lines.append(f"| {_cell(name)} | {count} |")
    else:
        lines.append("| - | 0 |")
    lines.append("")

    lines.append("## Transport counts (all tool calls)")
    lines.append("")
    lines.append("| transport | calls |")
    lines.append("| --- | --- |")
    mcp_n = transport_counts.get("mcp", 0)
    other_n = sum(c for t, c in transport_counts.items() if t != "mcp")
    for transport, count in sorted(transport_counts.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {_cell(transport)} | {count} |")
    if not transport_counts:
        lines.append("| - | 0 |")
    lines.append(f"| (mcp total) | {mcp_n} |")
    lines.append(f"| (non-mcp total) | {other_n} |")
    lines.append("")

    lines.append("## Pure-tool transports (search_corpus / calculate / property_metrics)")
    lines.append("")
    lines.append("| task_id | r | tool | transport |")
    lines.append("| --- | --- | --- | --- |")
    for task_id, name, repeat, transport in pure_rows:
        t = transport if transport is not None else "-"
        lines.append(f"| {_cell(task_id)} | {repeat} | {_cell(name)} | {_cell(t)} |")
    if not pure_rows:
        lines.append("| - | - | - | - |")
    pure_transports = Counter((t if t is not None else "-") for _, _, _, t in pure_rows)
    lines.append("")
    lines.append("| transport | pure_tool_calls |")
    lines.append("| --- | --- |")
    for transport, count in sorted(pure_transports.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {_cell(transport)} | {count} |")
    if not pure_transports:
        lines.append("| - | 0 |")
    all_mcp = bool(pure_rows) and all(t == "mcp" for _, _, _, t in pure_rows)
    lines.append("")
    lines.append(f"all_pure_tool_calls_transport_mcp: {all_mcp}")
    lines.append("")

    lines.append("## First / last task seconds")
    lines.append("")
    lines.append("| which | task_id | r | seconds |")
    lines.append("| --- | --- | --- | --- |")
    if rows:
        first = rows[0]
        last = rows[-1]
        lines.append(
            f"| first | {_cell(first['task_id'])} | {first['repeat']} | "
            f"{first['seconds']:.6f} |"
        )
        lines.append(
            f"| last | {_cell(last['task_id'])} | {last['repeat']} | "
            f"{last['seconds']:.6f} |"
        )
    else:
        lines.append("| first | - | - | - |")
        lines.append("| last | - | - | - |")
    lines.append("")
    return "\n".join(lines)


def _summary_metrics_section(summary: dict) -> list[str]:
    lines = [
        "## Summary metrics",
        "",
        "| metric | value |",
        "| --- | --- |",
    ]
    for key in _METRIC_KEYS:
        if key not in summary:
            continue
        lines.append(f"| {key} | {_fmt(summary[key])} |")
    flaky = summary.get("flaky") or []
    lines.append(f"| flaky | {_cell(', '.join(flaky) if flaky else '-')} |")
    lines.append("")
    by_kind = summary.get("by_kind") or {}
    if by_kind:
        lines.append("## Summary pass rates by kind")
        lines.append("")
        lines.append("| kind | pass_rate |")
        lines.append("| --- | --- |")
        for kind in sorted(by_kind):
            lines.append(f"| {_cell(kind)} | {_fmt(by_kind[kind])} |")
        lines.append("")
    return lines


def _failure_task_section(summary: dict, by_id: dict) -> list[str]:
    rates = summary.get("rates") or {}
    failed_ids = set(summary.get("failed") or [])
    task_ids = sorted({tid for tid, rate in rates.items() if rate is not None and rate < 1.0} | failed_ids)
    lines = [
        "## Failure-task table",
        "",
        "| task_id | kind | rate |",
        "| --- | --- | --- |",
    ]
    if not task_ids:
        lines.append("| - | - | - |")
    else:
        for task_id in task_ids:
            kind = by_id[task_id].kind if task_id in by_id else "-"
            rate = rates.get(task_id)
            lines.append(f"| {_cell(task_id)} | {_cell(kind)} | {_fmt(rate)} |")
    lines.append("")
    return lines


def _compare_section(
    tag: str,
    summary: dict,
    other_tag: str,
    other: dict,
) -> list[str]:
    left_tag, right_tag, left, right = _ordered_pair(tag, summary, other_tag, other)
    title = f"## {left_tag} vs {right_tag}"
    lines = [
        title,
        "",
        f"| metric | {left_tag} | {right_tag} | delta |",
        "| --- | --- | --- | --- |",
    ]
    for key in _METRIC_KEYS:
        if key not in left and key not in right:
            continue
        a = left.get(key)
        b = right.get(key)
        lines.append(f"| {key} | {_fmt(a)} | {_fmt(b)} | {_delta(a, b)} |")
    left_flaky = ", ".join(left.get("flaky") or []) or "-"
    right_flaky = ", ".join(right.get("flaky") or []) or "-"
    lines.append(f"| flaky | {_cell(left_flaky)} | {_cell(right_flaky)} | - |")
    lines.append("")
    lines.append(f"| task_id | {left_tag} | {right_tag} | delta |")
    lines.append("| --- | --- | --- | --- |")
    left_rates = left.get("rates") or {}
    right_rates = right.get("rates") or {}
    for task_id in sorted(set(left_rates) | set(right_rates)):
        a = left_rates.get(task_id)
        b = right_rates.get(task_id)
        lines.append(f"| {_cell(task_id)} | {_fmt(a)} | {_fmt(b)} | {_delta(a, b)} |")
    if not left_rates and not right_rates:
        lines.append("| - | - | - | - |")
    lines.append("")
    return lines


def _ordered_pair(
    tag: str,
    summary: dict,
    other_tag: str,
    other: dict,
) -> tuple[str, str, dict, dict]:
    preferred = ("first", "final")
    if {tag, other_tag} <= set(preferred):
        order = {name: index for index, name in enumerate(preferred)}
        if order[tag] <= order[other_tag]:
            return tag, other_tag, summary, other
        return other_tag, tag, other, summary
    if tag <= other_tag:
        return tag, other_tag, summary, other
    return other_tag, tag, other, summary


def _fmt(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return f"{value:.4f}"
    return _cell(value)


def _delta(a: object, b: object) -> str:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        diff = float(b) - float(a)
        sign = "+" if diff >= 0 else ""
        if isinstance(a, int) and isinstance(b, int) and not isinstance(a, bool) and not isinstance(b, bool):
            return f"{sign}{int(diff)}"
        return f"{sign}{diff:.4f}"
    return "-"


def _cell(value: object) -> str:
    text = str(value)
    return text.replace("|", "\\|").replace("\n", " ")


if __name__ == "__main__":
    raise SystemExit(main())
