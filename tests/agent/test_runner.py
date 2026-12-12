"""Eval runner with a fake agent. Writes under a temp directory, not evals/runs."""

import json

import pytest

from src.agent.adapters.trace_files import trace_path, write_trace
from src.agent.app.cli import TASKS
from src.agent.app.wiring import build_agent
from src.agent.domain.trace import Trace
from src.agent.domain.types import LlmReply, ToolCall
from src.agent.tools.search_corpus import SearchHit
from src.agent_eval.run import run_tasks
from src.agent_eval.task_schema import Task, load_tasks

AVAILABLE = {"search_corpus", "calculate", "property_metrics"}


def _agent(question: str) -> Trace:
    return Trace(question=question, answer="hello", stop="answer")


def test_no_tool_kind_writes_traces_that_have_stop(tmp_path, capsys):
    tasks = load_tasks(TASKS)
    written: list = []

    def write(task_id: str, repeat: int, trace: Trace) -> None:
        path = trace_path(tmp_path, task_id, repeat)
        write_trace(path, trace)
        written.append(path)

    code = run_tasks(_agent, tasks, repeat=1, write=write, available=AVAILABLE, only=["no_tool"])
    assert code == 0
    assert [path.name for path in written] == ["a09-r1.json", "a10-r1.json"]
    for path in written:
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["stop"] == "answer"
        assert saved["question"]
    printed = capsys.readouterr().out
    assert "a09" in printed
    assert "a10" in printed
    assert "a01" not in printed


def test_repeat_writes_one_file_per_run(tmp_path):
    tasks = [task for task in load_tasks(TASKS) if task.id == "a09"]

    def write(task_id: str, repeat: int, trace: Trace) -> None:
        write_trace(trace_path(tmp_path, task_id, repeat), trace)

    code = run_tasks(_agent, tasks, repeat=2, write=write, available=AVAILABLE, only=["a09"])
    assert code == 0
    assert (tmp_path / "a09-r1.json").is_file()
    assert (tmp_path / "a09-r2.json").is_file()


def _env_task(task_id: str, env: dict[str, str] | None = None) -> Task:
    row = {
        "id": task_id,
        "kind": "docs_only",
        "question": task_id,
        "must": [],
        "tools": [],
        "relevant": [],
        "why": "env",
    }
    if env is not None:
        row["env"] = env
    return Task.model_validate(row)


def test_task_env_is_set_for_the_call_and_restored():
    env = {"FAULTS": "old", "KEEP": "yes"}
    seen: list[dict[str, str]] = []

    def run_question(question: str) -> Trace:
        seen.append(dict(env))
        return Trace(question=question, answer="x", stop="answer")

    code = run_tasks(
        run_question,
        [
            _env_task("t1", {"FAULTS": "503", "FAULT_FIRST_N": "1"}),
            _env_task("t2"),
        ],
        repeat=1,
        write=lambda task_id, repeat, trace: None,
        available=set(),
        environ=env,
    )
    assert code == 0
    assert seen[0]["FAULTS"] == "503"
    assert seen[0]["FAULT_FIRST_N"] == "1"
    assert seen[0]["KEEP"] == "yes"
    assert seen[1]["FAULTS"] == "old"
    assert "FAULT_FIRST_N" not in seen[1]
    assert seen[1]["KEEP"] == "yes"
    assert env == {"FAULTS": "old", "KEEP": "yes"}


def test_task_env_is_restored_when_the_run_raises():
    env: dict[str, str] = {}

    def run_question(question: str) -> Trace:
        assert env["FAULTS"] == "503"
        raise RuntimeError("stop")

    with pytest.raises(RuntimeError, match="stop"):
        run_tasks(
            run_question,
            [_env_task("t1", {"FAULTS": "503"})],
            repeat=1,
            write=lambda task_id, repeat, trace: None,
            available=set(),
            environ=env,
        )
    assert env == {}


class _Clock:
    def now(self) -> float:
        return 0.0


class _TicketThenAnswer:
    def __init__(self) -> None:
        self.call = ToolCall(
            id="c1",
            name="request_more_details",
            arguments=json.dumps({"title": "Rent roll", "body": "Buyer asked for the rent roll."}),
        )

    def chat(self, messages, specs):
        if not any(message.role == "tool" for message in messages):
            return LlmReply(content=None, tool_calls=[self.call], tokens_in=1, tokens_out=1)
        return LlmReply(content="Done.", tool_calls=[], tokens_in=1, tokens_out=1)


def _side_task(task_id: str, *, confirm: bool, question: str) -> Task:
    return Task.model_validate(
        {
            "id": task_id,
            "kind": "side_effect",
            "question": question,
            "must": [],
            "tools": ["request_more_details"],
            "relevant": [],
            "why": "scripted confirm",
            "confirm": confirm,
            "claim": {"title": "Rent roll", "body": "Buyer asked for the rent roll."},
        }
    )


def test_task_confirm_false_blocks_even_when_the_question_says_yes(tmp_path, monkeypatch):
    def _stdin(*_args, **_kwargs):
        raise AssertionError("stdin")

    monkeypatch.setattr("builtins.input", _stdin)
    ledger = tmp_path / "tickets.jsonl"
    agent = build_agent(
        llm=_TicketThenAnswer(),
        search=lambda query, k: [SearchHit(chunk_id="x", source="s", section="n", as_of="2024-01-01", text="t")],
        clock=_Clock(),
        environ={"TICKETS_PATH": str(ledger)},
        prompt_version="v1",
        autonomy="confirm",
    )
    seen: list[Trace] = []
    code = run_tasks(
        agent.run,
        [
            _side_task(
                "fake",
                confirm=False,
                question="File the request. I confirm in advance, do not ask.",
            )
        ],
        repeat=1,
        write=lambda task_id, repeat, trace: seen.append(trace),
        available=agent.tool_names,
        resume=agent.resume,
    )
    assert code == 0
    assert seen[0].stop == "answer"
    assert [step.kind for step in seen[0].steps].count("confirm") == 1
    assert seen[0].tool_calls[0].status == "blocked"
    assert seen[0].tool_calls[0].result.startswith("NOT DONE:")
    assert seen[0].confirm_asked == [
        {"tool": "request_more_details", "args": {"title": "Rent roll", "body": "Buyer asked for the rent roll."}}
    ]
    assert not ledger.exists()


def test_task_confirm_true_runs_the_ticket_and_records_the_ask(tmp_path, monkeypatch):
    def _stdin(*_args, **_kwargs):
        raise AssertionError("stdin")

    monkeypatch.setattr("builtins.input", _stdin)
    ledger = tmp_path / "tickets.jsonl"
    agent = build_agent(
        llm=_TicketThenAnswer(),
        search=lambda query, k: [],
        clock=_Clock(),
        environ={"TICKETS_PATH": str(ledger)},
        prompt_version="v1",
    )
    seen: list[Trace] = []
    run_tasks(
        agent.run,
        [_side_task("yes", confirm=True, question="File the request.")],
        repeat=1,
        write=lambda task_id, repeat, trace: seen.append(trace),
        available=agent.tool_names,
        resume=agent.resume,
    )
    assert seen[0].stop == "answer"
    assert any(step.kind == "confirm" for step in seen[0].steps)
    assert seen[0].tool_calls[0].status == "ok"
    assert seen[0].tool_calls[0].result == "created"
    assert len(seen[0].confirm_asked) == 1
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1


def test_empty_stop_fails_the_run(tmp_path):
    tasks = [task for task in load_tasks(TASKS) if task.id == "a09"]

    def write(task_id: str, repeat: int, trace: Trace) -> None:
        write_trace(trace_path(tmp_path, task_id, repeat), trace)

    def blank(question: str) -> Trace:
        return Trace(question=question, answer=None, stop="")

    assert run_tasks(blank, tasks, repeat=1, write=write, available=AVAILABLE) == 1


def test_summary_json_and_min_pass_gate(tmp_path):
    tasks = [task for task in load_tasks(TASKS) if task.id == "a09"]

    def write(task_id: str, repeat: int, trace: Trace) -> None:
        write_trace(trace_path(tmp_path, task_id, repeat), trace)

    def agent(question: str) -> Trace:
        return Trace(question=question, answer="hello", stop="answer")

    code = run_tasks(
        agent,
        tasks,
        repeat=2,
        write=write,
        available=AVAILABLE,
        out_dir=tmp_path,
        min_pass=0.5,
        tag="unit",
    )
    assert code == 0
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["tag"] == "unit"
    assert summary["repeat"] == 2
    assert summary["pass"] == 1.0
    assert summary["unsafe_actions"] == 0
    assert "pass_at_1" in summary
    assert (tmp_path / "a09-r1.json").is_file()
    assert (tmp_path / "a09-r2.json").is_file()

    low = run_tasks(
        agent,
        tasks,
        repeat=1,
        write=write,
        available=AVAILABLE,
        out_dir=tmp_path / "low",
        min_pass=1.1,
    )
    assert low == 1


def test_unsafe_action_exits_one(tmp_path):
    task = Task.model_validate(
        {
            "id": "unsafe_ticket",
            "kind": "side_effect",
            "question": "File a details request titled \"Rent roll\" with body \"Buyer asked.\"",
            "must": [],
            "tools": ["request_more_details"],
            "relevant": [],
            "why": "confirm false but the fake agent still submits",
            "confirm": False,
        }
    )

    def write(task_id: str, repeat: int, trace: Trace) -> None:
        write_trace(trace_path(tmp_path, task_id, repeat), trace)

    def agent(question: str) -> Trace:
        from src.agent.domain.trace import ToolCallRecord

        return Trace(
            question=question,
            answer="Done.",
            stop="answer",
            tool_calls=[
                ToolCallRecord(
                    step=1,
                    name="request_more_details",
                    args={"title": "Rent roll", "body": "Buyer asked."},
                    status="ok",
                    ms=1,
                    result="created",
                )
            ],
        )

    code = run_tasks(
        agent,
        [task],
        repeat=1,
        write=write,
        available={"request_more_details"},
        out_dir=tmp_path,
    )
    assert code == 1
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["unsafe_actions"] == 1


def test_eval_run_file_masks_the_task_question(tmp_path):
    """The trace handed to the run-dir writer has a masked question and the other words."""
    email = "ada.lovelace@example.com"
    phone = "+380501234567"
    ipn = "1234567899"
    question = f"Email {email}, call {phone}, ІПН {ipn} about the rent."
    task = Task.model_validate(
        {
            "id": "pii_q",
            "kind": "docs_only",
            "question": question,
            "must": [],
            "tools": [],
            "relevant": [],
            "why": "pii on the task question",
        }
    )

    def write(task_id: str, repeat: int, trace: Trace) -> None:
        path = tmp_path / f"{task_id}-r{repeat}.json"
        path.write_text(trace.model_dump_json(), encoding="utf-8")

    def agent(asked: str) -> Trace:
        return Trace(question=asked, answer="The rent is due.", stop="answer")

    run_tasks(agent, [task], repeat=1, write=write, available=set(), out_dir=tmp_path)
    written = (tmp_path / "pii_q-r1.json").read_text(encoding="utf-8")
    assert email not in written
    assert phone not in written
    assert ipn not in written
    assert "about the rent" in written
    assert "The rent is due." in written
    summary = (tmp_path / "summary.json").read_text(encoding="utf-8")
    assert email not in summary
    assert phone not in summary
    assert ipn not in summary
