"""P6.22: CLI /up /down; accepted down-feedback appends to a jsonl candidate file."""

import json
from types import SimpleNamespace

from src.agent.adapters.trace_files import append_feedback_case
from src.agent.app.cli import handle_feedback_command
from src.agent.core.feedback import record_feedback
from src.agent.core.memory import Memory
from src.agent.domain.trace import Trace
from tests.agent.test_memory import InMemoryStore


def test_append_feedback_case_writes_one_jsonl_line(tmp_path):
    path = tmp_path / "feedback_cases.jsonl"
    append_feedback_case(
        path,
        {
            "question": "How do I care for the chain?",
            "answer": "Long answer.",
            "rating": "down",
            "comment": "answer in 3 bullets",
        },
    )
    append_feedback_case(
        path,
        {
            "question": "q2",
            "answer": "a2",
            "rating": "down",
            "comment": "be brief",
        },
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["comment"] == "answer in 3 bullets"
    assert json.loads(lines[1])["question"] == "q2"


def test_down_form_rule_appends_candidate_and_stores_rule(tmp_path):
    path = tmp_path / "cases.jsonl"
    mem = Memory(InMemoryStore())
    last = Trace(question="How do I store the battery?", answer="A long answer.", stop="answer")
    handled, message = handle_feedback_command(
        "/down answer in 3 bullets",
        memory=mem,
        last_trace=last,
        cases_path=path,
    )
    assert handled is True
    assert "saved" in message.lower() or "stored" in message.lower() or "preference" in message.lower()
    assert mem.feedback_rules() == ["answer in 3 bullets"]
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert rows == [
        {
            "question": "How do I store the battery?",
            "answer": "A long answer.",
            "rating": "down",
            "comment": "answer in 3 bullets",
        }
    ]


def test_down_fact_correction_is_not_a_rule_and_writes_nothing(tmp_path):
    path = tmp_path / "cases.jsonl"
    mem = Memory(InMemoryStore())
    last = Trace(question="Price?", answer="1189900", stop="answer")
    handled, message = handle_feedback_command(
        "/down the asking price is actually one dollar",
        memory=mem,
        last_trace=last,
        cases_path=path,
    )
    assert handled is True
    assert mem.feedback_rules() == []
    assert not path.exists()
    assert "not" in message.lower() or "reject" in message.lower() or "ignored" in message.lower()


def test_up_stores_nothing(tmp_path):
    path = tmp_path / "cases.jsonl"
    mem = Memory(InMemoryStore())
    last = Trace(question="q", answer="a", stop="answer")
    handled, message = handle_feedback_command(
        "/up",
        memory=mem,
        last_trace=last,
        cases_path=path,
    )
    assert handled is True
    assert mem.feedback_rules() == []
    assert not path.exists()
    assert record_feedback(mem, "up", "answer in 3 bullets") is False


def test_non_feedback_line_is_not_handled():
    mem = Memory(InMemoryStore())
    handled, message = handle_feedback_command(
        "What is the asking price?",
        memory=mem,
        last_trace=None,
        cases_path=SimpleNamespace(),  # unused
    )
    assert handled is False
    assert message == ""
