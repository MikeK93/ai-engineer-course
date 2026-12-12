"""Pause, export, new loop, restore, resume — same Trace as in-process resume."""

import json

from src.agent.core.executor import Executor
from src.agent.core.guard import Guard
from src.agent.core.loop import AgentLoop
from src.agent.core.retry import RetryPolicy
from src.agent.domain.types import LlmReply, Message, ToolCall, ToolOutcome
from src.agent.tools.ticket import TicketArgs

_TICKET = {"title": "Rent roll", "body": "Need it."}


class FrozenClock:
    def now(self) -> float:
        return 0.0


class ScriptedLlm:
    def __init__(self, replies: list[LlmReply]) -> None:
        self._replies = list(replies)

    def chat(self, messages: list[Message], specs) -> LlmReply:
        return self._replies.pop(0)


class _TicketPort:
    def __init__(self) -> None:
        self.calls = 0

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        return ToolOutcome(text="created", status="ok")


def _ticket_call() -> ToolCall:
    return ToolCall(
        id="c1",
        name="request_more_details",
        arguments=json.dumps(_TICKET),
    )


def _replies() -> list[LlmReply]:
    return [
        LlmReply(content=None, tool_calls=[_ticket_call()], tokens_in=2, tokens_out=1),
        LlmReply(content="Done.", tool_calls=[], tokens_in=3, tokens_out=1),
    ]


def _loop(replies: list[LlmReply], port: _TicketPort) -> AgentLoop:
    executor = Executor(
        {"request_more_details": TicketArgs},
        port,
        FrozenClock(),
        deadline=60,
        retry=RetryPolicy({"request_more_details": False}, sleep=lambda _delay: None, jitter=lambda: 0.0),
        guard=Guard("confirm", {"request_more_details"}),
    )
    return AgentLoop(
        ScriptedLlm(replies),
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(),
    )


def test_restore_resume_matches_in_process_resume(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("stdin")))

    inline_port = _TicketPort()
    inline = _loop(_replies(), inline_port)
    assert inline.run("File a details request.").stop == "confirm"
    inline_done = inline.resume(True)

    export_port = _TicketPort()
    first = _loop(_replies(), export_port)
    assert first.run("File a details request.").stop == "confirm"
    checkpoint = first.export_checkpoint()

    second = _loop([_replies()[1]], export_port)
    second.restore(checkpoint)
    restored_done = second.resume(True)

    assert export_port.calls == 1
    assert restored_done.model_dump() == inline_done.model_dump()
