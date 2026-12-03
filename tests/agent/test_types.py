"""Domain types for one model turn. `arguments` stays the raw string the model wrote."""

from src.agent.domain.types import Limits, LlmReply, Message, StopReason, ToolCall, ToolOutcome


def test_tool_call_keeps_broken_json_as_text():
    call = ToolCall(id="c1", name="calculate", arguments="{not json")
    assert call.arguments == "{not json"
    assert call.name == "calculate"


def test_messages_and_reply_round_trip():
    call = ToolCall(id="c1", name="search_corpus", arguments='{"query": "price"}')
    reply = LlmReply(content=None, tool_calls=[call], tokens_in=12, tokens_out=4)
    messages = [
        Message(role="system", content="You are a helpful assistant."),
        Message(role="user", content="What is the price?"),
        Message(role="assistant", content="", tool_calls=[call]),
        Message(role="tool", content="10", tool_call_id="c1"),
    ]
    assert reply.tool_calls[0].arguments.startswith("{")
    assert [message.role for message in messages] == ["system", "user", "assistant", "tool"]
    assert messages[3].tool_call_id == "c1"


def test_outcome_limits_and_stop_reason_construct():
    outcome = ToolOutcome(text="92.5", status="ok")
    limits = Limits(
        max_steps=6,
        max_tokens=20_000,
        max_usd=0.01,
        max_seconds=60,
        max_call_seconds=15,
        max_repeats=2,
    )
    reason: StopReason = "answer"
    assert outcome.status == "ok"
    assert limits.max_steps == 6
    assert limits.max_call_seconds == 15
    assert limits.max_repeats == 2
    assert reason == "answer"
