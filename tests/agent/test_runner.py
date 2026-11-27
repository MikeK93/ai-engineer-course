"""Eval runner with a fake agent. Writes under a temp directory, not evals/runs."""

import json

import pytest

from src.agent.adapters.trace_files import trace_path, write_trace
from src.agent.app.cli import TASKS
from src.agent.domain.trace import Trace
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


def test_empty_stop_fails_the_run(tmp_path):
    tasks = [task for task in load_tasks(TASKS) if task.id == "a09"]

    def write(task_id: str, repeat: int, trace: Trace) -> None:
        write_trace(trace_path(tmp_path, task_id, repeat), trace)

    def blank(question: str) -> Trace:
        return Trace(question=question, answer=None, stop="")

    assert run_tasks(blank, tasks, repeat=1, write=write, available=AVAILABLE) == 1
