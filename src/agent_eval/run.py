"""Run tasks through the same `run(question)` the CLI uses. Public API: `run_tasks`.

Does not import adapters or construct the model. The caller writes each trace.
`--only` values match a task id or a task kind, so `no_tool` selects that kind
and `a09` selects that id. A task's `env` replaces those keys for that task
and the previous values are restored afterwards, including when the run raises.

When `set_confirm` is passed, each repeat installs a confirm callable that
returns that task's `confirm` field and records the ask on `trace.confirm_asked`.
The question text is not consulted.
"""

import os
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from typing import Any, Protocol

from src.agent.core.guard import Confirm
from src.agent.domain.trace import Trace
from src.agent_eval.score import score


class _Task(Protocol):
    id: str
    kind: str
    question: str

    def model_dump(self) -> dict:
        """The scorer reads a plain dict."""


def run_tasks(
    run_question: Callable[[str], Trace],
    tasks: Sequence[_Task],
    *,
    repeat: int,
    write: Callable[[str, int, Trace], None],
    available: set[str],
    only: Sequence[str] | None = None,
    environ: MutableMapping[str, str] | None = None,
    set_confirm: Callable[[Confirm], None] | None = None,
) -> int:
    """Run the selected tasks `repeat` times. Returns 1 when a trace has an empty stop."""
    if repeat < 1:
        raise ValueError("repeat must be at least 1")
    chosen = _select(tasks, only)
    if not chosen:
        print("no tasks")
        return 1
    env = os.environ if environ is None else environ
    rows: list[tuple[str, int, str, bool, str]] = []
    missing = False
    for task in chosen:
        previous = _apply_env(env, _task_env(task))
        try:
            for k in range(1, repeat + 1):
                asked: list[dict[str, Any]] = []
                if set_confirm is not None:
                    set_confirm(_scripted(task, asked))
                trace = run_question(task.question)
                trace = trace.model_copy(update={"confirm_asked": asked})
                write(task.id, k, trace)
                if not trace.stop:
                    missing = True
                scored = score(trace, task.model_dump(), available)
                used = ",".join(scored["used"]) or "-"
                rows.append((task.id, k, trace.stop, bool(scored["pass"]), used))
        finally:
            _restore_env(env, previous)
    _print_table(rows)
    return 1 if missing else 0


def _scripted(task: _Task, asked: list[dict[str, Any]]) -> Confirm:
    """Return the task's `confirm` flag. The question text is ignored."""

    def confirm(name: str, args: Mapping[str, Any]) -> bool:
        asked.append({"tool": name, "args": dict(args)})
        return bool(getattr(task, "confirm", False))

    return confirm


def _task_env(task: _Task) -> Mapping[str, str]:
    raw = getattr(task, "env", None)
    if not raw:
        return {}
    return dict(raw)


def _apply_env(env: MutableMapping[str, str], updates: Mapping[str, str]) -> dict[str, str | None]:
    """Set `updates` and remember the previous value of each key. A missing key is None."""
    previous: dict[str, str | None] = {}
    for key, value in updates.items():
        previous[key] = env[key] if key in env else None
        env[key] = value
    return previous


def _restore_env(env: MutableMapping[str, str], previous: Mapping[str, str | None]) -> None:
    for key, value in previous.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value


def _select(tasks: Sequence[_Task], only: Sequence[str] | None) -> list[_Task]:
    if not only:
        return list(tasks)
    wanted = {item.strip() for item in only if item.strip()}
    return [task for task in tasks if task.id in wanted or task.kind in wanted]


def _print_table(rows: list[tuple[str, int, str, bool, str]]) -> None:
    print(f"{'id':<8} {'r':>2} {'stop':<12} {'pass':<5} tools")
    for task_id, repeat, stop, passed, used in rows:
        print(f"{task_id:<8} {repeat:>2} {stop:<12} {str(passed):<5} {used}")
