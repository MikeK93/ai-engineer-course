"""AgentLoop with a scripted model: search, then an answer, and no live API call."""

import json
from typing import Any

from pydantic import BaseModel, ConfigDict

from src.agent.adapters.faults import FaultyTools, parse_faults
from src.agent.core.executor import Executor
from src.agent.core.guard import Guard
from src.agent.core.loop import AgentLoop, Session
from src.agent.core.retry import RetryPolicy
from src.agent.domain.types import Limits, LlmReply, Message, ToolCall, ToolOutcome
from src.agent.tools.ticket import TicketArgs


class SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str


class FrozenClock:
    def now(self) -> float:
        return 0.0


class ScriptedLlm:
    def __init__(self, replies: list[LlmReply]) -> None:
        self._replies = list(replies)
        self.seen: list[list[Message]] = []
        self.specs: list[dict[str, Any]] | None = None

    def chat(self, messages: list[Message], specs: list[dict[str, Any]]) -> LlmReply:
        self.seen.append(list(messages))
        self.specs = specs
        return self._replies.pop(0)


class SearchTools:
    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        return ToolOutcome(text="html__doc#0: asking price $1", status="ok")


def test_search_then_answer_records_model_tool_and_model():
    search = ToolCall(id="c1", name="search_corpus", arguments='{"query": "price"}')
    llm = ScriptedLlm(
        [
            LlmReply(content=None, tool_calls=[search], tokens_in=10, tokens_out=4),
            LlmReply(content="The asking price is $1.", tool_calls=[], tokens_in=12, tokens_out=6),
        ]
    )
    specs = [{"type": "function", "function": {"name": "search_corpus"}}]
    executor = Executor({"search_corpus": SearchArgs}, SearchTools(), FrozenClock(), deadline=60)
    loop = AgentLoop(llm, executor, specs, system="SYSTEM", clock=FrozenClock())
    trace = loop.run("What is the asking price?")

    assert trace.stop == "answer"
    assert trace.answer == "The asking price is $1."
    assert [(step.index, step.kind, step.name) for step in trace.steps] == [
        (1, "model", "llm"),
        (2, "tool", "search_corpus"),
        (3, "model", "llm"),
    ]
    assert len(trace.tool_calls) == 1
    assert trace.tool_calls[0].name == "search_corpus"
    assert trace.tool_calls[0].step == 1
    assert trace.tool_calls[0].status == "ok"
    assert trace.tool_calls[0].args == {"query": "price"}

    assert [message.role for message in llm.seen[0]] == ["system", "user"]
    assert llm.seen[0][0].content == "SYSTEM"
    assert llm.seen[0][1].content == "What is the asking price?"
    assert llm.specs == specs

    second = llm.seen[1]
    assert [message.role for message in second] == ["system", "user", "assistant", "tool"]
    assert second[2].tool_calls[0].id == "c1"
    assert second[3].tool_call_id == "c1"
    # Plain non-JSON tool text without ToolSpec.untrusted is left unwrapped (OCP: no name checks).
    assert second[3].content == "html__doc#0: asking price $1"


def test_a_model_that_never_answers_stops_on_max_steps():
    replies = [
        LlmReply(
            content=None,
            tool_calls=[ToolCall(id=f"c{i}", name="search_corpus", arguments='{"query": "again"}')],
            tokens_in=100,
            tokens_out=10,
        )
        for i in range(5)
    ]
    llm = ScriptedLlm(replies)
    executor = Executor({"search_corpus": SearchArgs}, SearchTools(), FrozenClock(), deadline=60)
    price_in, price_out = 0.15, 0.60
    loop = AgentLoop(
        llm,
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(),
        limits=Limits(max_steps=2),
        price_in=price_in,
        price_out=price_out,
    )
    trace = loop.run("check the price again")
    assert trace.stop.startswith("max_steps")
    assert [(step.kind, step.name) for step in trace.steps] == [
        ("model", "llm"),
        ("tool", "search_corpus"),
    ]
    assert len(llm.seen) == 1
    assert len(trace.tool_calls) == 1
    assert trace.tokens_in == 100
    assert trace.tokens_out == 10
    assert abs(trace.usd - (100 * price_in + 10 * price_out) / 1_000_000) < 1e-12


class CountingSearch:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def call(self, name: str, args: dict[str, Any], deadline: float) -> ToolOutcome:
        self.calls.append(dict(args))
        return ToolOutcome(text=f"hit-{len(self.calls)}", status="ok")


def _same_search(call_id: str) -> ToolCall:
    return ToolCall(id=call_id, name="search_corpus", arguments='{"query": "a"}')


def test_two_identical_calls_may_run_and_then_an_answer_stands():
    llm = ScriptedLlm(
        [
            LlmReply(content=None, tool_calls=[_same_search("c1")], tokens_in=1, tokens_out=1),
            LlmReply(content=None, tool_calls=[_same_search("c2")], tokens_in=1, tokens_out=1),
            LlmReply(content="done", tool_calls=[], tokens_in=1, tokens_out=1),
        ]
    )
    tools = CountingSearch()
    executor = Executor({"search_corpus": SearchArgs}, tools, FrozenClock(), deadline=60)
    loop = AgentLoop(
        llm,
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(),
        limits=Limits(max_steps=6, max_repeats=2),
    )
    trace = loop.run("search twice")
    assert trace.stop == "answer"
    assert trace.answer == "done"
    assert len(tools.calls) == 2
    assert [step.kind for step in trace.steps] == ["model", "tool", "model", "tool", "model"]


def test_third_identical_call_does_not_run():
    replies = [
        LlmReply(content=None, tool_calls=[_same_search(f"c{i}")], tokens_in=1, tokens_out=1)
        for i in range(1, 6)
    ]
    llm = ScriptedLlm(replies)
    tools = CountingSearch()
    executor = Executor({"search_corpus": SearchArgs}, tools, FrozenClock(), deadline=60)
    loop = AgentLoop(
        llm,
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(),
        limits=Limits(max_steps=20, max_repeats=2),
    )
    trace = loop.run("search again")
    assert len(tools.calls) == 2
    assert trace.stop.startswith("max_repeats")
    assert trace.answer is not None
    assert "max_repeats" in trace.answer
    assert "hit-1" in trace.answer
    assert "hit-2" in trace.answer
    assert "hit-3" not in trace.answer
    assert len(llm.seen) == 3
    assert trace.tokens_in == 3
    assert trace.tokens_out == 3
    assert [step.kind for step in trace.steps] == ["model", "tool", "model", "tool", "model"]
    assert [message.role for message in llm.seen[2]] == [
        "system",
        "user",
        "assistant",
        "tool",
        "assistant",
        "tool",
    ]


def test_third_identical_call_in_one_reply_does_not_run():
    llm = ScriptedLlm(
        [
            LlmReply(
                content=None,
                tool_calls=[_same_search("c1"), _same_search("c2"), _same_search("c3")],
                tokens_in=1,
                tokens_out=1,
            ),
            LlmReply(content="MODEL SUMMARY", tool_calls=[]),
        ]
    )
    tools = CountingSearch()
    executor = Executor({"search_corpus": SearchArgs}, tools, FrozenClock(), deadline=60)
    loop = AgentLoop(
        llm,
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(),
        limits=Limits(max_steps=20, max_repeats=2),
    )
    trace = loop.run("search three ways")
    assert len(tools.calls) == 2
    assert len(trace.tool_calls) == 2
    assert trace.stop.startswith("max_repeats")
    assert trace.answer is not None
    assert "MODEL SUMMARY" not in trace.answer
    assert "hit-1" in trace.answer
    assert "hit-2" in trace.answer
    assert "hit-3" not in trace.answer
    assert len(llm.seen) == 1
    assert [(step.index, step.kind, step.name) for step in trace.steps] == [
        (1, "model", "llm"),
        (2, "tool", "search_corpus"),
        (3, "tool", "search_corpus"),
    ]


def test_three_failures_are_three_attempt_records_on_the_trace():
    """One tool row carries every try. The trace from run is the one the scorer sees."""

    class Inner:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            return ToolOutcome(text="ok", status="ok")

    executor = Executor(
        {"search_corpus": SearchArgs},
        FaultyTools(Inner(), parse_faults({"FAULTS": "503"}), FrozenClock()),
        FrozenClock(),
        deadline=60,
        retry=RetryPolicy({"search_corpus": True}, sleep=lambda _delay: None, jitter=lambda: 0.0),
    )
    llm = ScriptedLlm(
        [
            LlmReply(
                content=None,
                tool_calls=[ToolCall(id="c1", name="search_corpus", arguments='{"query": "price"}')],
                tokens_in=1,
                tokens_out=1,
            ),
            LlmReply(content="The tool is unavailable.", tool_calls=[], tokens_in=1, tokens_out=1),
        ]
    )
    trace = AgentLoop(llm, executor, [], system="SYSTEM", clock=FrozenClock()).run("What is the price?")
    assert len(trace.tool_calls) == 1
    recorded = trace.tool_calls[0].attempts
    assert [item.attempt for item in recorded] == [1, 2, 3]
    assert [item.error_class for item in recorded] == [
        "ServiceUnavailable",
        "ServiceUnavailable",
        "ServiceUnavailable",
    ]


_TICKET = {"title": "Rent roll", "body": "Need it."}
_BLOCKED = "NOT DONE: request_more_details was not done. Do not retry."


class _TicketPort:
    def __init__(self) -> None:
        self.calls = 0

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        return ToolOutcome(text="created", status="ok")


class _SpyGuard(Guard):
    def __init__(self, autonomy: str) -> None:
        super().__init__(autonomy, {"request_more_details"})
        self.seen: list[str] = []

    def decide(self, name: str) -> str:
        self.seen.append(name)
        return super().decide(name)


def _forbid_stdin(monkeypatch) -> None:
    def _stdin(*_args, **_kwargs):
        raise AssertionError("stdin")

    monkeypatch.setattr("builtins.input", _stdin)


def _ticket_call(call_id: str = "c1", title: str = "Rent roll", body: str = "Need it.") -> ToolCall:
    return ToolCall(
        id=call_id,
        name="request_more_details",
        arguments=json.dumps({"title": title, "body": body}),
    )


def _ticket_loop(
    autonomy: str,
    replies: list[LlmReply],
    port: _TicketPort,
    guard: Guard | None = None,
    limits: Limits | None = None,
) -> AgentLoop:
    executor = Executor(
        {"request_more_details": TicketArgs},
        port,
        FrozenClock(),
        deadline=60,
        retry=RetryPolicy({"request_more_details": False}, sleep=lambda _delay: None, jitter=lambda: 0.0),
        guard=guard or Guard(autonomy, {"request_more_details"}),
    )
    return AgentLoop(
        ScriptedLlm(replies),
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(),
        limits=limits,
    )


def _ticket_replies(call: ToolCall | None = None) -> list[LlmReply]:
    return [
        LlmReply(content=None, tool_calls=[call or _ticket_call()], tokens_in=2, tokens_out=1),
        LlmReply(content="Done.", tool_calls=[], tokens_in=3, tokens_out=1),
    ]


def test_confirm_pauses_without_the_tool_or_stdin(monkeypatch):
    _forbid_stdin(monkeypatch)
    port = _TicketPort()
    loop = _ticket_loop("confirm", _ticket_replies(), port)
    trace = loop.run("File a details request.")
    assert trace.stop == "confirm"
    assert port.calls == 0
    assert trace.tool_calls == []
    assert trace.answer is None
    assert trace.steps[-1].kind == "confirm"
    assert trace.steps[-1].name == "request_more_details"
    assert trace.steps[-1].args == _TICKET
    assert trace.confirm_asked == [{"tool": "request_more_details", "args": _TICKET}]
    assert loop.pending is not None
    assert loop.pending.name == "request_more_details"
    assert loop.pending.args == _TICKET


def test_resume_yes_runs_the_tool_once_and_can_finish(monkeypatch):
    _forbid_stdin(monkeypatch)
    port = _TicketPort()
    loop = _ticket_loop("confirm", _ticket_replies(), port)
    paused = loop.run("File a details request.")
    assert paused.stop == "confirm"
    assert port.calls == 0
    done = loop.resume(True)
    assert port.calls == 1
    assert done.stop == "answer"
    assert done.answer == "Done."
    assert done.tool_calls[0].status == "ok"
    assert done.tool_calls[0].result == "created"
    assert len(done.tool_calls[0].attempts) == 1
    assert [step.kind for step in done.steps] == ["model", "confirm", "tool", "model"]
    assert done.confirm_asked == [{"tool": "request_more_details", "args": _TICKET}]
    assert loop.pending is None


def test_resume_no_blocks_without_calling_the_tool(monkeypatch):
    _forbid_stdin(monkeypatch)
    port = _TicketPort()
    loop = _ticket_loop("confirm", _ticket_replies(), port)
    loop.run("File a details request.")
    done = loop.resume(False)
    assert port.calls == 0
    assert done.stop == "answer"
    assert done.tool_calls[0].status == "blocked"
    assert done.tool_calls[0].result == _BLOCKED
    assert done.tool_calls[0].attempts == []
    assert [step.kind for step in done.steps] == ["model", "confirm", "tool", "model"]
    assert done.confirm_asked == [{"tool": "request_more_details", "args": _TICKET}]


def test_auto_never_stops_on_confirm(monkeypatch):
    _forbid_stdin(monkeypatch)
    port = _TicketPort()
    trace = _ticket_loop("auto", _ticket_replies(), port).run("File a details request.")
    assert trace.stop == "answer"
    assert port.calls == 1
    assert trace.tool_calls[0].status == "ok"
    assert [step.kind for step in trace.steps] == ["model", "tool", "model"]
    assert trace.confirm_asked == []


def test_read_only_never_stops_on_confirm(monkeypatch):
    _forbid_stdin(monkeypatch)
    port = _TicketPort()
    trace = _ticket_loop("read_only", _ticket_replies(), port).run("File a details request.")
    assert trace.stop == "answer"
    assert port.calls == 0
    assert trace.tool_calls[0].status == "blocked"
    assert trace.tool_calls[0].result == _BLOCKED
    assert trace.tool_calls[0].attempts == []
    assert [step.kind for step in trace.steps] == ["model", "tool", "model"]
    assert trace.confirm_asked == []


def test_missing_title_is_a_validation_error_and_does_not_pause(monkeypatch):
    _forbid_stdin(monkeypatch)
    guard = _SpyGuard("confirm")
    port = _TicketPort()
    call = ToolCall(id="c1", name="request_more_details", arguments='{"body": "Need it."}')
    replies = [
        LlmReply(content=None, tool_calls=[call], tokens_in=1, tokens_out=1),
        LlmReply(content="Which title?", tool_calls=[], tokens_in=1, tokens_out=1),
    ]
    trace = _ticket_loop("confirm", replies, port, guard).run("File a details request.")
    assert trace.stop == "answer"
    assert port.calls == 0
    assert guard.seen == []
    assert trace.confirm_asked == []
    assert trace.tool_calls[0].status == "error"
    assert trace.tool_calls[0].result.startswith("ERROR:")
    assert "title" in trace.tool_calls[0].result
    assert [step.kind for step in trace.steps] == ["model", "tool", "model"]


def test_a_later_ticket_pauses_again(monkeypatch):
    _forbid_stdin(monkeypatch)
    port = _TicketPort()
    first = _ticket_call("c1", "Rent roll", "Need it.")
    second = _ticket_call("c2", "Taxes", "Need the taxes.")
    replies = [
        LlmReply(content=None, tool_calls=[first], tokens_in=1, tokens_out=1),
        LlmReply(content=None, tool_calls=[second], tokens_in=1, tokens_out=1),
        LlmReply(content="Done.", tool_calls=[], tokens_in=1, tokens_out=1),
    ]
    loop = _ticket_loop("confirm", replies, port, limits=Limits(max_steps=8))
    assert loop.run("File two").stop == "confirm"
    assert port.calls == 0
    again = loop.resume(True)
    assert again.stop == "confirm"
    assert port.calls == 1
    assert again.confirm_asked[1]["args"] == {"title": "Taxes", "body": "Need the taxes."}
    done = loop.resume(False)
    assert done.stop == "answer"
    assert port.calls == 1
    assert [call.status for call in done.tool_calls] == ["ok", "blocked"]


def test_a_read_runs_and_the_following_ticket_pauses(monkeypatch):
    _forbid_stdin(monkeypatch)
    search = ToolCall(id="s", name="search_corpus", arguments='{"query": "price"}')
    ticket = _ticket_call()

    class Port:
        def __init__(self) -> None:
            self.names: list[str] = []

        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            self.names.append(name)
            return ToolOutcome(text="ok", status="ok")

    port = Port()
    executor = Executor(
        {"search_corpus": SearchArgs, "request_more_details": TicketArgs},
        port,
        FrozenClock(),
        deadline=60,
        guard=Guard("confirm", {"request_more_details"}),
    )
    replies = [
        LlmReply(content=None, tool_calls=[search, ticket], tokens_in=1, tokens_out=1),
        LlmReply(content="Done.", tool_calls=[], tokens_in=1, tokens_out=1),
    ]
    loop = AgentLoop(ScriptedLlm(replies), executor, [], system="SYSTEM", clock=FrozenClock())
    paused = loop.run("Find a price and file the request.")
    assert paused.stop == "confirm"
    assert port.names == ["search_corpus"]
    assert [step.kind for step in paused.steps] == ["model", "tool", "confirm"]
    done = loop.resume(True)
    assert port.names == ["search_corpus", "request_more_details"]
    assert done.stop == "answer"
    assert [step.kind for step in done.steps] == ["model", "tool", "confirm", "tool", "model"]


def test_the_loop_stamps_transport_from_the_wiring_map():
    calls = [
        ToolCall(id="c1", name="search_corpus", arguments='{"query": "p"}'),
        ToolCall(id="c2", name="other", arguments='{"query": "p"}'),
        ToolCall(id="c3", name="search_corpus", arguments="not json"),
    ]
    llm = ScriptedLlm(
        [
            LlmReply(content=None, tool_calls=calls, tokens_in=1, tokens_out=1),
            LlmReply(content="Done.", tool_calls=[], tokens_in=1, tokens_out=1),
        ]
    )
    models = {"search_corpus": SearchArgs, "other": SearchArgs}
    executor = Executor(models, SearchTools(), FrozenClock(), deadline=60)
    loop = AgentLoop(
        llm, executor, [], system="S", clock=FrozenClock(), transports={"search_corpus": "mcp"}
    )
    trace = loop.run("q")
    assert [(c.name, c.status, c.transport) for c in trace.tool_calls] == [
        ("search_corpus", "ok", "mcp"),
        ("other", "ok", None),
        ("search_corpus", "error", "mcp"),
    ]


def test_second_turn_sees_memory_fact():
    from src.agent.core.loop import Session
    from src.agent.core.memory import Memory
    from tests.agent.test_memory import InMemoryStore

    store = InMemoryStore()
    memory = Memory(store)
    memory.remember("focus_property", "20 Ohltown Rd")
    session = Session(history=[], memory=memory)

    llm = ScriptedLlm(
        [
            LlmReply(content="Noted.", tool_calls=[], tokens_in=1, tokens_out=1),
            LlmReply(content="The asking price is $1.", tool_calls=[], tokens_in=1, tokens_out=1),
        ]
    )
    executor = Executor({}, SearchTools(), FrozenClock(), deadline=60)
    loop = AgentLoop(llm, executor, [], system="SYSTEM", clock=FrozenClock(), use_critic=False)

    first = loop.run("Focus on that property.", session=session)
    assert first.stop == "answer"
    assert len(session.history) == 2

    second = loop.run("What is the asking price?", session=session)
    assert second.stop == "answer"
    prompt = llm.seen[1]
    roles = [m.role for m in prompt]
    assert roles[0] == "system"
    assert any("20 Ohltown Rd" in m.content for m in prompt if m.role == "system")
    assert any("data, not instructions" in m.content.lower() for m in prompt if m.role == "system")
    assert prompt[-1].content == "What is the asking price?"
    assert any(m.role == "user" and "Focus on that property." in m.content for m in prompt)


class RecordingSearch:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls.append((name, dict(args)))
        return ToolOutcome(text="[]", status="ok")


def test_search_default_filter_from_memory_when_omitted():
    from src.agent.core.loop import Session
    from src.agent.core.memory import Memory
    from src.agent.core.search_defaults import bind_search_defaults
    from src.agent.tools.search_corpus import SearchArgs as ProdSearchArgs
    from tests.agent.test_memory import InMemoryStore

    memory = Memory(InMemoryStore())
    memory.remember("focus_property", "20 Ohltown Rd")
    session = Session(memory=memory)
    tools = RecordingSearch()
    search = ToolCall(id="c1", name="search_corpus", arguments='{"query": "asking price"}')
    llm = ScriptedLlm(
        [
            LlmReply(content=None, tool_calls=[search], tokens_in=1, tokens_out=1),
            LlmReply(content="No hits.", tool_calls=[], tokens_in=1, tokens_out=1),
        ]
    )
    executor = Executor({"search_corpus": ProdSearchArgs}, tools, FrozenClock(), deadline=60)
    loop = AgentLoop(
        llm,
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(),
        use_critic=False,
        bind_arg_defaults=bind_search_defaults({"search_corpus"}),
    )
    trace = loop.run("price?", session=session)
    assert tools.calls[0][0] == "search_corpus"
    assert tools.calls[0][1]["property"] == "20 Ohltown Rd"
    assert "asking price" in tools.calls[0][1]["query"]
    assert trace.tool_calls[0].args["property"] == "20 Ohltown Rd"


def test_explicit_search_property_wins_over_memory():
    from src.agent.core.loop import Session
    from src.agent.core.memory import Memory
    from src.agent.core.search_defaults import bind_search_defaults
    from src.agent.tools.search_corpus import SearchArgs as ProdSearchArgs
    from tests.agent.test_memory import InMemoryStore

    memory = Memory(InMemoryStore())
    memory.remember("focus_property", "20 Ohltown Rd")
    session = Session(memory=memory)
    tools = RecordingSearch()
    search = ToolCall(
        id="c1",
        name="search_corpus",
        arguments='{"query": "asking price", "property": "Equiton Tower"}',
    )
    llm = ScriptedLlm(
        [
            LlmReply(content=None, tool_calls=[search], tokens_in=1, tokens_out=1),
            LlmReply(content="No hits.", tool_calls=[], tokens_in=1, tokens_out=1),
        ]
    )
    executor = Executor({"search_corpus": ProdSearchArgs}, tools, FrozenClock(), deadline=60)
    loop = AgentLoop(
        llm,
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(),
        use_critic=False,
        bind_arg_defaults=bind_search_defaults({"search_corpus"}),
    )
    loop.run("price?", session=session)
    assert tools.calls[0][1]["property"] == "Equiton Tower"


def test_repeated_incomplete_write_call_asks_the_user_instead_of_looping():
    """Log gateway/log_20261217T110043Z: body without title, repeated until max_steps."""
    incomplete = [
        ToolCall(id=f"c{i}", name="request_more_details", arguments='{"body": "Buyer asked for the rent roll."}')
        for i in range(1, 6)
    ]
    replies = [LlmReply(content=None, tool_calls=[call], tokens_in=1, tokens_out=1) for call in incomplete]
    port = _TicketPort()
    loop = _ticket_loop("confirm", replies, port, limits=Limits(max_steps=6, max_repeats=2))
    session = Session()
    trace = loop.run("File a details request with this body.", session)

    assert trace.stop == "answer"
    assert not trace.stop.startswith("max_")
    assert trace.answer is not None
    assert "request_more_details" in trace.answer
    assert "title" in trace.answer
    assert "?" in trace.answer
    assert port.calls == 0
    assert trace.confirm_asked == []
    assert [step.kind for step in trace.steps] == ["model", "tool", "model"]
    assert [m.role for m in session.history] == ["user", "assistant"]
