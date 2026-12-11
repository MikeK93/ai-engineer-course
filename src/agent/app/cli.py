"""Agent commands. Public API: `agent_lint`, `agent_ask`, `agent_repl`,
`handle_feedback_command`, `confirm_cli`, `serve_api`, `trace_last`.

`agent_lint` reads the task file and the chunk ids, then prints lint problems.
The linter itself does not open either file. `agent_ask` prints one question's
steps, with each tool result under its tool step, then the answer. `agent_repl`
loops questions on one session; `/up` and `/down <comment>` record feedback.
Accepted form rules also append a candidate line to `evals/feedback_cases.jsonl`.
When a run stops on `confirm`, `confirm_cli` asks on stdin and the run resumes.
The wiring lives in `wiring.py`.
"""

import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from src.agent.adapters.trace_files import append_feedback_case
from src.agent.core.feedback import record_feedback
from src.agent.core.loop import Session
from src.agent.core.memory import Memory
from src.agent.domain.trace import Trace
from src.agent_eval.lint import lint
from src.agent_eval.task_schema import load_tasks

ROOT = Path(__file__).resolve().parents[3]
TASKS = ROOT / "evals" / "agent_tasks.json"
# Poisoned build includes HW02 docs + fixtures; agent/MCP use index_hw03.
CHUNKS = ROOT / "data" / "poisoned" / "chunks.jsonl"
FEEDBACK_CASES = ROOT / "evals" / "feedback_cases.jsonl"


def ablation_from_args(args) -> dict:
    """Read ablation flags from argparse namespace into `build_agent` kwargs."""
    from src.agent_eval.run import ablation_kwargs

    return ablation_kwargs(
        no_memory=bool(getattr(args, "no_memory", False)),
        fixed_rag=bool(getattr(args, "fixed_rag", False)),
        no_critic=bool(getattr(args, "no_critic", False)),
        budget=int(getattr(args, "budget", 1500)),
    )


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


def handle_feedback_command(
    line: str,
    *,
    memory: Memory | None,
    last_trace: Trace | None,
    cases_path: Path,
) -> tuple[bool, str]:
    """Handle `/up` or `/down <comment>`. Returns `(handled, user_message)`.

    Only accepted form rules from `/down` are stored and appended as candidates.
    Fact corrections and policy comments are rejected by `record_feedback`.
    """
    text = line.strip()
    if text == "/up":
        if memory is not None:
            record_feedback(memory, "up")
        return True, "Thanks."
    if text.startswith("/down"):
        comment = text[5:].strip()
        if memory is None:
            return True, "No memory store; feedback ignored."
        accepted = record_feedback(memory, "down", comment)
        if not accepted:
            return True, "Comment not accepted as a form preference."
        if last_trace is not None:
            append_feedback_case(
                Path(cases_path),
                {
                    "question": last_trace.question,
                    "answer": last_trace.answer or "",
                    "rating": "down",
                    "comment": comment,
                },
            )
        return True, "Form preference saved."
    return False, ""


def agent_ask(
    question: str,
    *,
    agent=None,
    autonomy: str = "confirm",
    session: Session | None = None,
) -> int:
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
        _run_and_print(agent, question, session=session)
        return 0
    finally:
        if own:
            agent.close()
            if mcp is not None:
                mcp.close()


def agent_repl(
    *,
    agent=None,
    autonomy: str = "confirm",
    cases_path: Path = FEEDBACK_CASES,
) -> int:
    """Interactive loop on one session. `/up`, `/down <comment>`, `/quit`."""
    own = agent is None
    mcp = None
    if agent is None:
        from src.agent.app.wiring import build_agent, open_mcp

        mcp = open_mcp(confirm=confirm_elicit)
        agent = build_agent(mcp=mcp, autonomy=autonomy)
    memory = getattr(agent, "memory", None)
    session = Session(memory=memory)
    last_trace: Trace | None = None
    print("/up — thumbs up; /down <comment> — form preference; /quit — exit")
    try:
        while True:
            try:
                line = input("You > ").strip()
            except EOFError:
                break
            if not line:
                continue
            if line in {"/quit", "/exit"}:
                break
            handled, message = handle_feedback_command(
                line,
                memory=memory,
                last_trace=last_trace,
                cases_path=cases_path,
            )
            if handled:
                print(message)
                continue
            last_trace = _run_and_print(agent, line, session=session)
        return 0
    finally:
        if own:
            agent.close()
            if mcp is not None:
                mcp.close()


def _run_and_print(agent, question: str, *, session: Session | None = None) -> Trace:
    """Run one question (with confirm loop), print the trace, return it."""
    run = getattr(agent, "run")
    try:
        trace = run(question, session=session) if session is not None else run(question)
    except TypeError:
        # Test doubles that only accept `question`.
        trace = run(question)
    while trace.stop == "confirm":
        pending = agent.pending
        if pending is None:
            raise RuntimeError("confirm stop without a pending call")
        allowed = confirm_cli(pending.name, pending.args)
        trace = agent.resume(allowed)
    _print_steps(trace)
    print(f"  Agent's head: Stop due to {trace.stop}")
    print(f"Agent > {trace.answer or ''}")
    return trace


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


def trace_last() -> int:
    """Pretty-print the newest gateway request. Reads the log; writes nothing."""
    raw = os.environ.get("GATEWAY_LOG_DIR", "").strip()
    directory = Path(raw) if raw else ROOT / "evals" / "runs" / "gateway"
    candidates: list[Path] = []
    named = directory / "requests.jsonl"
    if named.is_file():
        candidates.append(named)
    if directory.is_dir():
        candidates.extend(path for path in directory.glob("log_*.json") if path.is_file())
    if not candidates:
        print("no request log", file=sys.stderr)
        return 1
    path = max(candidates, key=lambda item: item.stat().st_mtime)
    row = None
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            row = parsed
    if row is None:
        print("no request log", file=sys.stderr)
        return 1
    tokens = row.get("tokens") if isinstance(row.get("tokens"), dict) else {}
    markers: list[str] = []
    trace = row.get("trace")
    if isinstance(trace, dict) and isinstance(trace.get("markers"), list):
        markers = [str(item) for item in trace["markers"]]
    lines = [
        f"stop    {row.get('stop', '')}",
        f"tokens  in={tokens.get('in', 0)} out={tokens.get('out', 0)}",
        f"cost    {row.get('cost', 0)}",
        f"flags   {', '.join(markers) if markers else '-'}",
        "stage            ms",
    ]
    stages = row.get("stages") if isinstance(row.get("stages"), list) else []
    for stage in stages:
        if not isinstance(stage, dict):
            continue
        ms = stage.get("ms")
        ms_text = "-" if ms is None else str(ms)
        lines.append(f"{stage.get('kind', '')} {stage.get('name', '')}  {ms_text}")
    print("\n".join(lines))
    return 0


def serve_api(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run the HTTP gateway on `host` and `port`."""
    import uvicorn

    from src.agent.app.api import create_app

    uvicorn.run(create_app(), host=host, port=port)


def agent_lint(tasks_path: Path = TASKS, chunks_path: Path = CHUNKS) -> int:
    """Print `N problem(s)`. Returns 0 when the task set is clean."""
    try:
        chunk_ids = _chunk_ids(chunks_path)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    tasks = [task.model_dump() for task in load_tasks(tasks_path)]
    problems = lint(tasks, chunk_ids)
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problem(s)")
    return 0 if not problems else 1


def _chunk_ids(path: Path) -> set[str]:
    if not path.is_file():
        message = f"{path} is absent."
        if path == CHUNKS:
            message += " Build it with: make poisoned"
        raise FileNotFoundError(message)
    ids: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                ids.add(json.loads(line)["chunk_id"])
    return ids
