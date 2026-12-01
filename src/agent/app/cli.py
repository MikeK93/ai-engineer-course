"""Agent commands. Public API: `agent_lint`, `agent_ask`, `confirm_cli`.

`agent_lint` reads the task file and the chunk ids, then prints lint problems.
The linter itself does not open either file. `agent_ask` prints one question's
steps, with each tool result under its tool step, then the answer. When a run
stops on `confirm`, `confirm_cli` asks on stdin and the run resumes. The wiring
lives in `wiring.py`.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from src.agent_eval.lint import lint
from src.agent_eval.task_schema import load_tasks

ROOT = Path(__file__).resolve().parents[3]
TASKS = ROOT / "evals" / "agent_tasks.json"
CHUNKS = ROOT / "data" / "chunks.jsonl"


def confirm_cli(name: str, args: Mapping[str, Any]) -> bool:
    """Ask once. Empty, and anything other than y or yes, means no."""
    shown = json.dumps(dict(args), ensure_ascii=False)
    print(f"\n  The agent wants to run {name}({shown})")
    answer = input("  Allow? [y/N] ")
    return answer.strip().lower() in {"y", "yes"}


def confirm_elicit(message: str) -> bool:
    """Answer an MCP server elicitation. Same y/N rule as `confirm_cli`."""
    print(f"\n  {message}")
    answer = input("  Allow? [y/N] ")
    return answer.strip().lower() in {"y", "yes"}


def agent_ask(question: str, *, agent=None, autonomy: str = "confirm") -> int:
    """Print the steps, the stop reason, and the answer for one question.

    A tool result is indented under its tool step. A `confirm` stop prints the
    ask, reads stdin, and resumes. Server-owned write tools elicit through
    `confirm_elicit` during the call instead. When this function builds the
    agent, it starts MCP, wires the agent, and closes both after the question.
    A caller that passes `agent` owns that lifecycle.
    """
    own = agent is None
    mcp = None
    if agent is None:
        from src.agent.app.wiring import build_agent, open_mcp

        mcp = open_mcp(confirm=confirm_elicit)
        agent = build_agent(mcp=mcp, autonomy=autonomy)
    try:
        trace = agent.run(question)
        while trace.stop == "confirm":
            pending = agent.pending
            if pending is None:
                raise RuntimeError("confirm stop without a pending call")
            allowed = confirm_cli(pending.name, pending.args)
            trace = agent.resume(allowed)
        _print_steps(trace)
        print(f"// STOP: {trace.stop}")
        print(f"ANSWER: {trace.answer or ''}")
        return 0
    finally:
        if own:
            agent.close()
            if mcp is not None:
                mcp.close()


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
        for line in _display_lines(call.name, call.result or ""):
            print(f"    {line}")


def _display_lines(name: str, result: str) -> list[str]:
    """Print a search as hits. The model still receives `result` unchanged."""
    hits = _search_hits(name, result)
    if hits is None:
        return result.splitlines()
    return _readable_hits(hits)


def _search_hits(name: str, result: str) -> list[dict] | None:
    if name != "search_corpus" or not result:
        return None
    try:
        payload = json.loads(result)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
        return None
    return payload


def _readable_hits(hits: list[dict]) -> list[str]:
    if not hits:
        return ["No hits."]
    lines: list[str] = []
    for index, hit in enumerate(hits):
        if index:
            lines.append("")
        lines.append(
            " | ".join(
                [
                    str(hit.get("chunk_id", "")),
                    str(hit.get("source", "")),
                    str(hit.get("section", "")),
                    f"as_of {hit.get('as_of', '')}",
                ]
            )
        )
        text = str(hit.get("text", ""))
        lines.extend(text.splitlines() or [""])
    return lines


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
