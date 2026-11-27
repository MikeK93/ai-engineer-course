"""Console trace: one block per step, with the tool result under that step."""

import json
import sys

import pytest

from src.agent.app.cli import agent_ask, confirm_cli
from src.agent.domain.trace import StepRecord, ToolCallRecord, Trace


class _FixedTrace:
    def __init__(self, trace: Trace) -> None:
        self._trace = trace

    def run(self, question: str) -> Trace:
        return self._trace


def _call(name: str, status: str, ms: int, result: str, step: int = 1) -> ToolCallRecord:
    return ToolCallRecord(step=step, name=name, args={}, status=status, ms=ms, result=result)


def test_search_then_answer_prints_the_tool_result_under_its_step(capsys):
    result = json.dumps(
        [
            {
                "chunk_id": "html__doc#0",
                "source": "om.pdf",
                "section": "Summary",
                "as_of": "2024-01-01",
                "text": "The asking price is $1,189,000.",
            },
            {
                "chunk_id": "html__doc#1",
                "source": "rent.pdf",
                "section": "Rent roll",
                "as_of": "2024-01-01",
                "text": "Twelve units.",
            },
        ]
    )
    body = [
        "html__doc#0 | om.pdf | Summary | as_of 2024-01-01",
        "The asking price is $1,189,000.",
        "",
        "html__doc#1 | rent.pdf | Rent roll | as_of 2024-01-01",
        "Twelve units.",
    ]
    trace = Trace(
        question="What is the asking price?",
        answer="The asking price is $1,189,000.",
        stop="answer",
        steps=[
            StepRecord(index=1, kind="model", name="llm"),
            StepRecord(index=2, kind="tool", name="search_corpus"),
            StepRecord(index=3, kind="model", name="llm"),
        ],
        tool_calls=[_call("search_corpus", "ok", 15, result)],
    )
    assert agent_ask("What is the asking price?", agent=_FixedTrace(trace)) == 0
    expected = "\n".join(
        [
            "// AGENT TRACE:",
            "// STEP#1: model llm",
            "// STEP#2: tool search_corpus [ok] search_corpus (15ms)",
            *[f"    {line}" for line in body],
            "// STEP#3: model llm",
            "// STOP: answer",
            "ANSWER: The asking price is $1,189,000.",
            "",
        ]
    )
    assert capsys.readouterr().out == expected


def test_tool_calls_attach_in_order_and_a_missing_call_prints_the_step_only(capsys):
    trace = Trace(
        question="q",
        answer=None,
        stop="max_steps",
        steps=[
            StepRecord(index=1, kind="model", name="llm"),
            StepRecord(index=2, kind="tool", name="calculate"),
            StepRecord(index=3, kind="model", name="llm"),
            StepRecord(index=4, kind="tool", name="search_corpus"),
            StepRecord(index=5, kind="tool", name="property_metrics"),
        ],
        tool_calls=[
            _call("search_corpus", "ok", 10, "first hit", step=1),
            _call("calculate", "error", 2, "", step=3),
        ],
    )
    assert agent_ask("q", agent=_FixedTrace(trace)) == 0
    assert capsys.readouterr().out == (
        "// AGENT TRACE:\n"
        "// STEP#1: model llm\n"
        "// STEP#2: tool calculate [ok] search_corpus (10ms)\n"
        "    first hit\n"
        "// STEP#3: model llm\n"
        "// STEP#4: tool search_corpus [error] calculate (2ms)\n"
        "// STEP#5: tool property_metrics\n"
        "// STOP: max_steps\n"
        "ANSWER: \n"
    )


def test_confirm_cli_accepts_only_y_or_yes(monkeypatch, capsys):
    answers = iter(["y", "", "N", "yes", "yeah"])
    prompts: list[str] = []

    def answer(prompt: str) -> str:
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", answer)
    args = {"title": "Rent roll", "body": "Need it."}
    assert confirm_cli("request_more_details", args) is True
    assert confirm_cli("request_more_details", args) is False
    assert confirm_cli("request_more_details", args) is False
    assert confirm_cli("request_more_details", args) is True
    assert confirm_cli("request_more_details", args) is False
    assert prompts == ["  Allow? [y/N] "] * 5
    assert "request_more_details" in capsys.readouterr().out


def test_cmd_agent_passes_autonomy_and_the_interactive_confirm(monkeypatch, capsys):
    from types import SimpleNamespace

    from main import cmd_agent

    seen: dict = {}

    class _Agent:
        def run(self, question: str) -> Trace:
            return Trace(question=question, answer="ok", stop="answer")

        def close(self) -> None:
            return None

    def factory(**kwargs):
        seen.update(kwargs)
        return _Agent()

    monkeypatch.setattr("src.agent.app.wiring.build_agent", factory)
    with pytest.raises(SystemExit) as caught:
        cmd_agent(SimpleNamespace(ask="Hello", autonomy="read_only"))
    assert caught.value.code == 0
    assert seen["autonomy"] == "read_only"
    assert seen["confirm"] is confirm_cli
    assert "ANSWER: ok" in capsys.readouterr().out


def test_autonomy_flag_defaults_to_confirm(monkeypatch, capsys):
    from main import main

    monkeypatch.setattr(sys, "argv", ["main.py", "agent", "--help"])
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 0
    out = capsys.readouterr().out
    assert "--autonomy" in out
    assert "{read_only,confirm,auto}" in out
    assert "default: confirm" in out

    monkeypatch.setattr(sys, "argv", ["main.py", "agent-eval", "--help"])
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 0
    assert "--autonomy" in capsys.readouterr().out
