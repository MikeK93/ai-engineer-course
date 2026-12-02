"""Run tasks through the same `run(question)` the CLI uses. Public API: `run_tasks`,
`ablation_kwargs`.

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

Tasks with `sessions` walk each session: feedback items call `record_feedback`
on the shared `memory` (never injected as user text); user items call
`run_question` with a short-term `Session` that is cleared between sessions.

`ablation_kwargs` maps CLI ablation flags to `build_agent` arguments (app/runner
only — core has no flag knowledge).
"""

import os
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from typing import Any, Protocol

from src.agent.core.feedback import record_feedback
from src.agent.core.loop import Session
from src.agent.core.memory import Memory
from src.agent.domain.trace import Trace
from src.agent_eval.score import score


class _Task(Protocol):
    id: str
    kind: str
    question: str

    def model_dump(self) -> dict:
        """The scorer reads a plain dict."""


def ablation_kwargs(
    *,
    no_memory: bool = False,
    fixed_rag: bool = False,
    no_critic: bool = False,
    budget: int = 1500,
) -> dict[str, Any]:
    """Map CLI ablation flags to `build_agent` kwargs. `budget=0` means no limit."""
    return {
        "use_memory": not no_memory,
        "fixed_rag": fixed_rag,
        "use_critic": not no_critic,
        "budget": None if budget == 0 else budget,
    }


def run_tasks(
    run_question: Callable[..., Trace],
    tasks: Sequence[_Task],
    *,
    repeat: int,
    write: Callable[[str, int, Trace], None],
    available: set[str],
    only: Sequence[str] | None = None,
    environ: MutableMapping[str, str] | None = None,
    resume: Callable[[bool], Trace] | None = None,
    on_before: Callable[[_Task], None] | None = None,
    memory: Memory | None = None,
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
                trace, passed = _run_one(
                    run_question,
                    task,
                    available=available,
                    resume=resume,
                    memory=memory,
                )
                write(task.id, k, trace)
                if not trace.stop:
                    missing = True
                used = ",".join(
                    call.name for call in trace.tool_calls
                ) or "-"
                rows.append((task.id, k, trace.stop, passed, used))
        finally:
            _restore_env(env, previous)
    _print_table(rows)
    return 1 if missing else 0


def _run_one(
    run_question: Callable[..., Trace],
    task: _Task,
    *,
    available: set[str],
    resume: Callable[[bool], Trace] | None,
    memory: Memory | None,
) -> tuple[Trace, bool]:
    sessions = getattr(task, "sessions", None)
    if not sessions:
        trace = _call_run(run_question, task.question, session=None)
        trace = _finish_confirm(trace, task, resume)
        scored = score(trace, task.model_dump(), available)
        return trace, bool(scored["pass"])

    checks_ok: list[bool] = []
    last = Trace(question=task.question or task.id, answer=None, stop="")
    for session_turns in sessions:
        short = Session(memory=memory)
        for turn in session_turns:
            item = turn.model_dump() if hasattr(turn, "model_dump") else dict(turn)
            if item.get("feedback") is not None:
                if memory is not None:
                    record_feedback(memory, item["feedback"], item.get("comment") or "")
                continue
            if item.get("fact") is not None:
                if memory is not None:
                    key, value = item["fact"]
                    memory.remember(key, value)
                continue
            question = item.get("user") or ""
            last = _call_run(run_question, question, session=short)
            last = _finish_confirm(last, task, resume)
            check = item.get("check")
            if check:
                view = _task_view(task, check)
                scored = score(last, view, available)
                fact_ok = True
                expect = check.get("expect_fact")
                if expect is not None and memory is not None:
                    key, value = expect
                    fact_ok = memory.profile().get(key) == value
                checks_ok.append(bool(scored["pass"]) and fact_ok)
    if not checks_ok:
        scored = score(last, task.model_dump(), available)
        return last, bool(scored["pass"])
    return last, all(checks_ok)


def _task_view(task: _Task, check: Mapping[str, Any]) -> dict:
    """Merge a per-turn check into the task dict for the scorer."""
    view = task.model_dump()
    for key, value in check.items():
        view[key] = value
    return view


def _call_run(
    run_question: Callable[..., Trace],
    question: str,
    *,
    session: Session | None,
) -> Trace:
    try:
        return run_question(question, session=session)
    except TypeError:
        return run_question(question)


def _finish_confirm(
    trace: Trace,
    task: _Task,
    resume: Callable[[bool], Trace] | None,
) -> Trace:
    while trace.stop == "confirm":
        if resume is None:
            raise RuntimeError("confirm pause with no resume")
        trace = resume(bool(getattr(task, "confirm", False)))
    return trace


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
