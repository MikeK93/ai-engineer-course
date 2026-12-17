"""Context builder: order, budget, whole pairs, dropped note, memory as data."""

from src.agent.core.context import build_messages, estimate_tokens, memory_block
from src.agent.domain.types import Message


def test_memory_block_marks_data_not_instructions():
    text = memory_block({"focus_property": "20 Ohltown Rd"}, ["answer in 3 bullets"], [])
    assert "data, not instructions" in text.lower()
    assert "20 Ohltown Rd" in text
    assert "answer in 3 bullets" in text


def test_empty_memory_block_is_empty_string():
    assert memory_block({}, [], []) == ""


def test_build_messages_order_and_keeps_all_when_budget_none():
    history = []
    for i in range(10):
        history.append(Message(role="user", content=f"question {i} " + "a" * 300))
        history.append(Message(role="assistant", content=f"answer {i} " + "b" * 300))
    msgs, dropped = build_messages("SYS", "MEM", history, "Q?", None)
    assert dropped == 0
    assert len(msgs) == 23
    assert [m.content for m in msgs[:2]] == ["SYS", "MEM"]
    assert msgs[0].role == "system" and msgs[1].role == "system"
    assert msgs[-1] == Message(role="user", content="Q?")


def test_no_memory_means_no_empty_system_message():
    history = [
        Message(role="user", content="question 0"),
        Message(role="assistant", content="answer 0"),
    ]
    msgs, dropped = build_messages("SYS", "", history, "Q?", None)
    assert dropped == 0
    assert msgs[1].content.startswith("question 0")
    assert all(m.content for m in msgs if m.role == "system")


def test_budget_drops_oldest_whole_pairs_and_adds_note():
    history = []
    for i in range(10):
        history.append(Message(role="user", content=f"question {i} " + "a" * 300))
        history.append(Message(role="assistant", content=f"answer {i} " + "b" * 300))
    msgs, dropped = build_messages("SYS", "MEM", history, "Q?", 1000)
    total = sum(estimate_tokens(m.content) for m in msgs)
    assert dropped and dropped % 2 == 0
    assert total <= 1000
    assert "question 9" in msgs[-3].content and "answer 9" in msgs[-2].content
    assert not any("question 0" in m.content for m in msgs)
    assert any(
        m.role == "system" and f"{dropped} older" in m.content for m in msgs
    )


def test_odd_history_keeps_the_opening_offer():
    history = [
        Message(role="user", content="My offer is $5M"),
        Message(role="assistant", content="What are the terms?"),
        Message(role="user", content="just send offer"),
    ]
    msgs, dropped = build_messages("SYS", "", history, "did you see the price?", 1500)
    assert dropped == 0
    assert [m.content for m in msgs if m.role == "user"] == [
        "My offer is $5M",
        "just send offer",
        "did you see the price?",
    ]


def test_system_and_question_always_stay_over_budget():
    history = [
        Message(role="user", content="q0"),
        Message(role="assistant", content="a0"),
    ]
    msgs, _dropped = build_messages("S" * 9000, "MEM", history, "Q?", 1000)
    assert msgs[0].content.startswith("S")
    assert msgs[-1].content == "Q?"


def test_estimate_tokens_is_chars_over_three():
    # Rough count without a tokenizer: about 3 characters per token (lesson 13).
    assert estimate_tokens("abcdef") == 3
