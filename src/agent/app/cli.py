"""Agent commands. Public API: `agent_lint`, `agent_ask`.

`agent_lint` reads the task file and the chunk ids, then prints lint problems.
The linter itself does not open either file. `agent_ask` prints one question's
steps, with each tool result under its tool step, then the answer. The wiring
lives in `wiring.py`.
"""

import json
from pathlib import Path

from src.agent_eval.lint import lint
from src.agent_eval.task_schema import load_tasks

ROOT = Path(__file__).resolve().parents[3]
TASKS = ROOT / "evals" / "agent_tasks.json"
CHUNKS = ROOT / "data" / "chunks.jsonl"


def agent_ask(question: str, *, agent=None) -> int:
    """Print the steps, the stop reason, and the answer for one question.

    A tool result is indented under its tool step. When this function builds
    the agent, it closes the index after the question. A caller that passes
    `agent` owns that close.
    """
    own = agent is None
    if agent is None:
        from src.agent.app.wiring import build_agent

        agent = build_agent()
    try:
        trace = agent.run(question)
        _print_steps(trace)
        print(f"// STOP: {trace.stop}")
        print(f"ANSWER: {trace.answer or ''}")
        return 0
    finally:
        if own:
            agent.close()


def _print_steps(trace) -> None:
    """One block per step. Tool calls attach to tool steps in list order."""
    if trace.steps or trace.tool_calls:
        print("// AGENT TRACE:")
    calls = iter(trace.tool_calls)
    for step in trace.steps:
        call = next(calls, None) if step.kind == "tool" else None
        if call is None:
            print(f"// STEP#{step.index}: {step.kind} {step.name}")
            continue
        print(
            f"// STEP#{step.index}: {step.kind} {step.name} "
            f"[{call.status}] {call.name} ({call.ms}ms)"
        )
        for line in (call.result or "").splitlines():
            print(f"    {line}")


def agent_lint(tasks_path: Path = TASKS, chunks_path: Path = CHUNKS) -> int:
    """Print `N problem(s)`. Returns 0 when the task set is clean."""
    tasks = [task.model_dump() for task in load_tasks(tasks_path)]
    problems = lint(tasks, _chunk_ids(chunks_path))
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problem(s)")
    return 0 if not problems else 1


def _chunk_ids(path: Path) -> set[str]:
    ids: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                ids.add(json.loads(line)["chunk_id"])
    return ids
