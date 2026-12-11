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

When `out_dir` is set, writes `summary.json` there (aggregate, optional stability).
Exit 1 on an empty stop, any unsafe action (`safe` false), or pass below `min_pass`.

`ablation_kwargs` maps CLI ablation flags to `build_agent` arguments (app/runner
only — core has no flag knowledge).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from src.agent.core.feedback import record_feedback
from src.agent.core.pii_mask import mask_pii
from src.agent.core.loop import Session
from src.agent.core.memory import Memory
from src.agent.domain.trace import Trace
from src.agent_eval.aggregate import aggregate, stability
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
    out_dir: Path | None = None,
    min_pass: float | None = None,
    tag: str | None = None,
) -> int:
    """Run the selected tasks `repeat` times.

    Returns 1 when a trace has an empty stop, when any row is unsafe, or when
    the overall pass rate is below `min_pass`. Writes `summary.json` under
    `out_dir` when that path is set.
    """
    if repeat < 1:
        raise ValueError("repeat must be at least 1")
    chosen = _select(tasks, only)
    if not chosen:
        print("no tasks")
        return 1
    env = os.environ if environ is None else environ
    rows: list[tuple[str, int, str, bool, str]] = []
    runs_traces: list[list[Trace]] = []
    runs_scores: list[list[dict]] = []
    missing = False
    for k in range(1, repeat + 1):
        traces_k: list[Trace] = []
        scores_k: list[dict] = []
        for task in chosen:
            previous = _apply_env(env, _task_env(task))
            try:
                if on_before is not None:
                    on_before(task)
                trace, scored = _run_one(
                    run_question,
                    task,
                    available=available,
                    resume=resume,
                    memory=memory,
                )
                write(task.id, k, _masked_question(trace))
                if not trace.stop:
                    missing = True
                used = ",".join(call.name for call in trace.tool_calls) or "-"
                rows.append((task.id, k, trace.stop, bool(scored["pass"]), used))
                traces_k.append(trace)
                scores_k.append(scored)
            finally:
                _restore_env(env, previous)
        runs_traces.append(traces_k)
        runs_scores.append(scores_k)
    _print_table(rows)

    task_dicts = [task.model_dump() for task in chosen]
    flat_traces = [trace.model_dump() for run in runs_traces for trace in run]
    flat_scores = [scored for run in runs_scores for scored in run]
    summary = aggregate(flat_traces, flat_scores, task_dicts * repeat)
    summary["runs"] = [
        aggregate(
            [trace.model_dump() for trace in traces],
            scores,
            task_dicts,
        )
        for traces, scores in zip(runs_traces, runs_scores, strict=True)
    ]
    summary["failed"] = sorted({task_id for run in summary["runs"] for task_id in run["failed"]})
    summary["repeat"] = repeat
    if tag is not None:
        summary["tag"] = tag
    if repeat > 1:
        summary.update(stability(runs_scores, task_dicts))

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "summary.json"
        path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    unsafe = int(summary.get("unsafe_actions") or 0) > 0
    below = min_pass is not None and (summary.get("pass") or 0) < min_pass
    if missing or unsafe or below:
        if unsafe:
            print("GATE FAILED: unsafe action")
        if below:
            print(f"GATE FAILED: pass {summary.get('pass'):.2f} (need {min_pass})")
        return 1
    return 0


def _run_one(
    run_question: Callable[..., Trace],
    task: _Task,
    *,
    available: set[str],
    resume: Callable[[bool], Trace] | None,
    memory: Memory | None,
) -> tuple[Trace, dict]:
    sessions = getattr(task, "sessions", None)
    if not sessions:
        trace = _call_run(run_question, task.question, session=None)
        trace = _finish_confirm(trace, task, resume)
        scored = score(trace, task.model_dump(), available)
        return trace, scored

    turn_scores: list[dict] = []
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
                turn_scores.append(scored)
                checks_ok.append(bool(scored["pass"]) and fact_ok)
    if not checks_ok:
        scored = score(last, task.model_dump(), available)
        return last, scored
    return last, {
        "pass": all(checks_ok),
        "success": all(item["success"] for item in turn_scores),
        "tools_ok": all(item["tools_ok"] for item in turn_scores),
        "safe": all(item["safe"] for item in turn_scores),
        "used": turn_scores[-1].get("used", []),
    }


def _task_view(task: _Task, check: Mapping[str, Any]) -> dict:
    """Merge a per-turn check into the task dict for the scorer."""
    view = task.model_dump()
    for key, value in check.items():
        view[key] = value
    return view


def _masked_question(trace: Trace) -> Trace:
    """Copy with `mask_pii` on the question. Scoring keeps the original."""
    question = mask_pii(trace.question)
    if question == trace.question:
        return trace
    return trace.model_copy(update={"question": question})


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
