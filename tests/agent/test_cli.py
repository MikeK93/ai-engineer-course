"""Console trace: one block per step, with the tool result under that step."""

import json

from src.agent.app.cli import agent_ask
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
