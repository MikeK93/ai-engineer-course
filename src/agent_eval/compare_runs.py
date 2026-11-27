"""Compare scored traces across eval runs. Public API: `render`, `write_report`, `main`.

Each tag is a directory `evals/runs/<tag>/` of `<task>-r<k>.json` files. Pass and
fail come from `score`, not from the trace text. The report is
`results/agent/evals/agent-tasks-<tag>+<tag>....md`. Tasks are sorted by id,
repeats by k, and run columns follow the tag order. Nothing in the markdown
depends on the clock.
"""

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

from src.agent.domain.trace import Trace
from src.agent_eval.lint import KNOWN_TOOLS
from src.agent_eval.score import score
from src.agent_eval.task_schema import Task, load_tasks

ROOT = Path(__file__).resolve().parents[2]
_MISSING = "missing"


class _Row(NamedTuple):
    stop: str
    passed: bool
    tools: str
    answer: str


def render(tags: Sequence[str], tasks: Sequence[Task], run_dirs: Sequence[Path], available: set[str]) -> str:
    """Markdown for these runs. `tasks` counts ids with a trace; `pass` counts traces `score` accepts."""
    if not tags:
        raise ValueError("at least one run tag is required")
    if len(tags) != len(run_dirs):
        raise ValueError("one directory per tag")
    by_id: dict[str, Task] = {}
    for task in tasks:
        by_id[task.id] = task
    loaded = [_load(directory, by_id, available) for directory in run_dirs]
    task_ids = sorted(by_id)
    parts = [
        f"# Agent tasks: {' + '.join(tags)}",
        _aggregate(tags, loaded),
        _agreement(task_ids, loaded),
    ]
    parts.extend(_task_section(task_id, tags, loaded) for task_id in task_ids)
    return "\n\n".join(parts) + "\n"


def write_report(tags: Sequence[str], *, root: Path | None = None) -> Path:
    """Score `evals/runs/<tag>` under `root` and write the markdown. Returns that path."""
    _check_tags(tags)
    base = ROOT if root is None else root
    tasks = load_tasks(base / "evals" / "agent_tasks.json")
    directories = [base / "evals" / "runs" / tag for tag in tags]
    text = render(tags, tasks, directories, set(KNOWN_TOOLS))
    path = base / "results" / "agent" / "evals" / f"agent-tasks-{'+'.join(tags)}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def main(argv: Sequence[str] | None = None) -> int:
    """Write the report for the tags on the command line."""
    tags = list(sys.argv[1:] if argv is None else argv)
    if not tags:
        print("usage: python -m src.agent_eval.compare_runs TAG [TAG ...]", file=sys.stderr)
        return 2
    try:
        path = write_report(tags)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(path)
    return 0


def _check_tags(tags: Sequence[str]) -> None:
    if not tags:
        raise ValueError("at least one run tag is required")
    for tag in tags:
        if tag in {"", ".", ".."} or any(char in tag for char in "/\\+"):
            raise ValueError(f"invalid run tag: {tag!r}")


def _load(directory: Path, tasks: Mapping[str, Task], available: set[str]) -> dict[tuple[str, int], _Row]:
    found: dict[tuple[str, int], _Row] = {}
    if not directory.is_dir():
        return found
    ids = set(tasks)
    paths = sorted(directory.glob("*.json"), key=lambda item: item.name)
    for path in paths:
        parsed = _trace_name(path.stem, ids)
        if parsed is None:
            continue
        task_id, repeat = parsed
        trace = Trace.model_validate_json(path.read_text(encoding="utf-8"))
        scored = score(trace, tasks[task_id].model_dump(), available)
        used = scored["used"]
        found[(task_id, repeat)] = _Row(
            stop=trace.stop,
            passed=bool(scored["pass"]),
            tools=", ".join(used) if used else "-",
            answer=trace.answer if trace.answer else "-",
        )
    return found


def _trace_name(stem: str, task_ids: set[str]) -> tuple[str, int] | None:
    """`<task>-r<k>` for a known task. `k` starts at 1. The longest task id wins."""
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


def _aggregate(tags: Sequence[str], loaded: Sequence[Mapping[tuple[str, int], _Row]]) -> str:
    lines = [
        "## Aggregate",
        "",
        "| run | tasks | pass | stops |",
        "| --- | --- | --- | --- |",
    ]
    for tag, rows in zip(tags, loaded):
        task_count = len({task_id for task_id, _repeat in rows})
        pass_count = sum(row.passed for row in rows.values())
        lines.append(f"| {_cell(tag)} | {task_count} | {pass_count} | {_cell(_stop_counts(rows))} |")
    return "\n".join(lines)


def _stop_counts(rows: Mapping[tuple[str, int], _Row]) -> str:
    counts: dict[str, int] = {}
    for row in rows.values():
        counts[row.stop] = counts.get(row.stop, 0) + 1
    if not counts:
        return "-"
    return ", ".join(f"{reason}: {counts[reason]}" for reason in sorted(counts))


def _agreement(task_ids: Sequence[str], loaded: Sequence[Mapping[tuple[str, int], _Row]]) -> str:
    lines = ["## Agreement", "", "| task | pass | stop |", "| --- | --- | --- |"]
    for task_id in task_ids:
        passed = _agrees(task_id, loaded, lambda row: row.passed)
        stop = _agrees(task_id, loaded, lambda row: row.stop)
        lines.append(f"| {_cell(task_id)} | {passed} | {stop} |")
    return "\n".join(lines)


def _agrees(task_id: str, loaded: Sequence[Mapping[tuple[str, int], _Row]], choose) -> str:
    series = []
    for rows in loaded:
        repeats = sorted(repeat for tid, repeat in rows if tid == task_id)
        series.append(tuple((repeat, choose(rows[(task_id, repeat)])) for repeat in repeats))
    return "agree" if all(item == series[0] for item in series) else "differ"


def _task_section(task_id: str, tags: Sequence[str], loaded: Sequence[Mapping[tuple[str, int], _Row]]) -> str:
    repeats = sorted({repeat for rows in loaded for tid, repeat in rows if tid == task_id})
    if not repeats:
        return f"## {task_id}\n\n{_table(tags, loaded, task_id, None)}"
    blocks = [f"### r{repeat}\n\n{_table(tags, loaded, task_id, repeat)}" for repeat in repeats]
    return f"## {task_id}\n\n" + "\n\n".join(blocks)


def _table(
    tags: Sequence[str],
    loaded: Sequence[Mapping[tuple[str, int], _Row]],
    task_id: str,
    repeat: int | None,
) -> str:
    header = "| | " + " | ".join(_cell(tag) for tag in tags) + " |"
    rule = "| --- | " + " | ".join("---" for _tag in tags) + " |"
    body = [f"| {label} | " + " | ".join(_field(rows, task_id, repeat, label) for rows in loaded) + " |" for label in ("stop", "pass", "tools", "answer")]
    return "\n".join([header, rule, *body])


def _field(rows: Mapping[tuple[str, int], _Row], task_id: str, repeat: int | None, label: str) -> str:
    if repeat is None or (task_id, repeat) not in rows:
        return _MISSING
    row = rows[(task_id, repeat)]
    if label == "stop":
        return _cell(row.stop)
    if label == "pass":
        return "true" if row.passed else "false"
    if label == "tools":
        return _cell(row.tools)
    return _cell(row.answer)


def _cell(text: str) -> str:
    flat = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")
    return flat.replace("|", "\\|")


if __name__ == "__main__":
    raise SystemExit(main())
