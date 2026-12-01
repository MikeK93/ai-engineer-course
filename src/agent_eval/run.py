"""Run tasks through the same `run(question)` the CLI uses. Public API: `run_tasks`.

Does not import adapters or construct the model. The caller writes each trace.
`--only` values match a task id or a task kind, so `no_tool` selects that kind
and `a09` selects that id. A task's `env` replaces those keys for that task
and the previous values are restored afterwards, including when the run raises.

When a run stops on `confirm`, `resume` is called with that task's `confirm`
field. The question text is not the permission. The written trace is the one
after that answer, and it still contains the pause step.

For MCP write tools (`confirmed_by_server`), confirmation happens during the
tool call via elicitation. Pass `on_before` so the caller can set the MCP
client's confirm callback from `task.confirm` before each run.
"""


import os
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from typing import Protocol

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
    resume: Callable[[bool], Trace] | None = None,
    on_before: Callable[[_Task], None] | None = None,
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
                if on_before is not None:
                    on_before(task)
                trace = run_question(task.question)
                while trace.stop == "confirm":
                    if resume is None:
                        raise RuntimeError("confirm pause with no resume")
                    trace = resume(bool(getattr(task, "confirm", False)))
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
