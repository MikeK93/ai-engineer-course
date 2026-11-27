"""Trace records round-trip through model_dump."""

from src.agent.domain.trace import StepRecord, ToolCallRecord, Trace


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
