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
    assert kinds == ["token", "done"]
    assert events[-1][1]["answer"] == "The asking price is 1189900."
    assert set(kinds) <= {"token", "done", "error"}


def test_sse_rejects_an_unknown_event():
    with pytest.raises(ValueError):
        sse_event("ping", {})
