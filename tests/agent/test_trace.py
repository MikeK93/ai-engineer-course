"""Trace records round-trip through model_dump."""

import pytest
from pydantic import ValidationError

from src.agent.core.executor import Executor
from src.agent.core.loop import AgentLoop
from src.agent.domain.trace import UNTRUSTED_INJECTION_MARKER, StepRecord, ToolCallRecord, Trace
from src.agent.domain.types import LlmReply, ToolOutcome


def test_trace_model_dump_roundtrip():
    calls = [
        ToolCallRecord(
            step=1,
            name="search_corpus",
            args={"query": "asking price"},
            status="ok",
            ms=12,
            result="1189900",
            attempt=1,
        ),
        ToolCallRecord(
            step=2,
            name="calculate",
            args={"expression": "1189900 / 5"},
            status="ok",
            ms=3,
            result="237980",
        ),
    ]
    steps = [
        StepRecord(index=1, kind="model", name="chat"),
        StepRecord(index=2, kind="tool", name="search_corpus"),
        StepRecord(index=3, kind="tool", name="calculate"),
    ]
    trace = Trace(
        question="What is the price per unit?",
        answer="237980",
        stop="answer",
        steps=steps,
        tool_calls=calls,
        tokens_in=20,
        tokens_out=8,
        usd=0.001,
        seconds=0.4,
    )
    again = Trace.model_validate(trace.model_dump())
    assert again == trace
    assert again.confirm_asked == []
    asked = trace.model_copy(
        update={"confirm_asked": [{"tool": "request_more_details", "args": {"title": "Rent roll"}}]}
    )
    restored = Trace.model_validate(asked.model_dump())
    assert restored.confirm_asked == [{"tool": "request_more_details", "args": {"title": "Rent roll"}}]
    assert again.tool_calls[1].attempt is None
    assert [(step.index, step.kind, step.name) for step in again.steps] == [
        (1, "model", "chat"),
        (2, "tool", "search_corpus"),
        (3, "tool", "calculate"),
    ]


class _Clock:
    def now(self) -> float:
        return 0.0


class _Llm:
    def chat(self, messages, specs) -> LlmReply:
        return LlmReply(content="2", tool_calls=[], tokens_in=1, tokens_out=1)


class _Tools:
    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        raise AssertionError(name)


def test_markers_default_empty_and_round_trip():
    trace = Trace(question="What is the price?", answer="1189900", stop="answer")
    assert trace.markers == []
    assert not hasattr(trace, "untrusted_injection_seen")
    assert "untrusted_injection_seen" not in trace.model_dump()
    assert UNTRUSTED_INJECTION_MARKER == "untrusted_injection"
    seen = trace.model_copy(update={"markers": [UNTRUSTED_INJECTION_MARKER]})
    again = Trace.model_validate(seen.model_dump())
    assert again.markers == [UNTRUSTED_INJECTION_MARKER]
    dumped = again.model_dump()
    assert dumped["markers"] == [UNTRUSTED_INJECTION_MARKER]
    with pytest.raises(ValidationError):
        Trace.model_validate({**dumped, "untrusted_injection_seen": True})


def test_fake_loop_model_step_has_ms():
    loop = AgentLoop(
        _Llm(),
        Executor({}, _Tools(), _Clock(), deadline=60),
        [],
        system="SYSTEM",
        clock=_Clock(),
        use_critic=False,
    )
    trace = loop.run("What is 1+1?")
    model_steps = [step for step in trace.steps if step.kind == "model"]
    assert model_steps
    assert all(step.ms is not None and step.ms >= 0 for step in model_steps)
    assert trace.ttft_ms is None
    assert trace.guardrails_ms is None
