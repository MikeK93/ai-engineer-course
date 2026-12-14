"""Output shape. No model and no HTTP client."""

import pytest

from src.agent.core.output_check import finish_events, sse_event


def test_empty_answer_takes_the_error_path():
    events = finish_events("answer", "")
    assert [kind for kind, _payload in events] == ["error"]
    assert events[0][1]["stop"] == "answer"
    assert events[0][1]["answer"] == ""


def test_finished_answer_is_non_empty():
    events = finish_events("answer", "The asking price is 1189900.")
    kinds = [kind for kind, _payload in events]
    assert kinds == ["done"]
    done = events[-1][1]
    assert done["stop"] == "answer"
    assert done["answer"] == "The asking price is 1189900."
    assert done["unverified"] is False
    assert done["cached"] is False


def test_limit_stop_is_a_done_event():
    events = finish_events("max_steps", "Partial answer: stopped by max_steps.")
    assert [kind for kind, _payload in events] == ["done"]
    assert events[0][1]["stop"] == "max_steps"
    assert events[0][1]["cached"] is False
    assert events[0][1]["unverified"] is False


def test_sse_rejects_an_unknown_event():
    with pytest.raises(ValueError):
        sse_event("ping", {})
    with pytest.raises(ValueError):
        sse_event("token", {})


def test_live_event_kinds_are_accepted():
    for kind in ("draft_delta", "draft_clear", "tool_start", "tool_result", "done", "error"):
        assert sse_event(kind, {"ok": True})[0] == kind
