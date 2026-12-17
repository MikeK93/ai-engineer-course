"""AgentLoop.arun with a scripted async model: one tool, then an answer.

`astream` yields live progress. The finished run is `AgentLoop.trace`, not an event.
"""

import asyncio

import pytest
from pydantic import BaseModel, ConfigDict

from src.agent.app.wiring import AgentSession
from src.agent.core.executor import Executor
from src.agent.core.guard import Guard
from src.agent.core.loop import AgentLoop, Session
from src.agent.domain.stream import DraftClear, DraftDelta, ToolEnded, ToolStarted
from src.agent.domain.trace import Trace
from src.agent.domain.types import Limits, LlmReply, ToolCall, ToolOutcome


class SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str


class FrozenClock:
    def now(self) -> float:
        return 0.0


class ScriptedAsyncLlm:
    def __init__(self, replies: list[LlmReply]) -> None:
        self._replies = list(replies)
        self.calls = 0

    async def achat(self, messages, specs) -> LlmReply:
        self.calls += 1
        return self._replies.pop(0)


class AsyncSearch:
    def __init__(self) -> None:
        self.calls = 0

    async def acall(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        return ToolOutcome(text="html__doc#0: asking price $1", status="ok")


def test_async_tool_then_answer():
    search = ToolCall(id="c1", name="search_corpus", arguments='{"query": "price"}')
    llm = ScriptedAsyncLlm(
        [
            LlmReply(content=None, tool_calls=[search], tokens_in=10, tokens_out=4),
            LlmReply(content="The asking price is $1.", tool_calls=[], tokens_in=12, tokens_out=6),
        ]
    )
    tools = AsyncSearch()
    executor = Executor({"search_corpus": SearchArgs}, tools, FrozenClock(), deadline=60)
    loop = AgentLoop(llm, executor, [], system="SYSTEM", clock=FrozenClock(), use_critic=False)
    trace = asyncio.run(loop.arun("What is the asking price?"))

    assert trace.stop == "answer"
    assert trace.answer == "The asking price is $1."
    assert llm.calls == 2
    assert tools.calls == 1
    assert trace.tool_calls[0].name == "search_corpus"
    assert trace.tool_calls[0].status == "ok"
    assert [(step.kind, step.name) for step in trace.steps] == [
        ("model", "llm"),
        ("tool", "search_corpus"),
        ("model", "llm"),
    ]


def test_async_stream_sets_ttft_on_first_content_delta():
    class Clock:
        def __init__(self) -> None:
            self.t = 10.0

        def now(self) -> float:
            self.t += 0.05
            return self.t

    class StreamLlm:
        async def astream(self, messages, specs):
            yield "The "
            yield "price is 2."
            yield LlmReply(content="The price is 2.", tool_calls=[], tokens_in=4, tokens_out=3)

    clock = Clock()
    loop = AgentLoop(
        StreamLlm(),
        Executor({}, AsyncSearch(), clock, deadline=60),
        [],
        system="SYSTEM",
        clock=clock,
        use_critic=False,
    )
    async def body():
        return [event async for event in loop.astream("What is the price?")]

    events = asyncio.run(body())
    trace = loop.trace
    assert trace is not None
    assert trace.stop == "answer"
    assert trace.answer == "The price is 2."
    assert trace.ttft_ms == 50
    assert trace.tokens_in == 4
    assert trace.tokens_out == 3
    assert [event.text for event in events] == ["The ", "price is 2."]
    assert all(not isinstance(event, Trace) for event in events)


class _Title(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str


class ScriptedStream:
    """One list of stream items per model turn. `achat` must not run."""

    def __init__(self, turns: list[list]) -> None:
        self._turns = [list(turn) for turn in turns]
        self.calls = 0
        self.chat_calls = 0

    async def achat(self, messages, specs) -> LlmReply:
        self.chat_calls += 1
        raise AssertionError("achat")

    async def astream(self, messages, specs):
        self.calls += 1
        for item in self._turns.pop(0):
            yield item


class GatedText:
    def __init__(self, first: str, reply: LlmReply) -> None:
        self.first = first
        self.reply = reply
        self.release = asyncio.Event()
        self.closed = False

    async def astream(self, messages, specs):
        try:
            yield self.first
            await self.release.wait()
            yield self.reply
        finally:
            self.closed = True


class ImmediateTool:
    def __init__(self, text: str = "chunk-secret") -> None:
        self.text = text
        self.calls = 0

    async def acall(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        return ToolOutcome(text=self.text, status="ok")


class GatedTool:
    def __init__(self, text: str = "chunk-secret") -> None:
        self.text = text
        self.release = asyncio.Event()
        self.started = asyncio.Event()
        self.cancelled = False
        self.calls = 0

    async def acall(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        self.started.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return ToolOutcome(text=self.text, status="ok")


class IdleTool:
    def __init__(self) -> None:
        self.calls = 0

    async def acall(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        return ToolOutcome(text="ran", status="ok")


def _loop(llm, tools, *, limits: Limits | None = None, guard: Guard | None = None, models=None) -> AgentLoop:
    executor = Executor(
        models or {"search_corpus": SearchArgs},
        tools,
        FrozenClock(),
        deadline=60,
        guard=guard,
    )
    return AgentLoop(
        llm,
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(),
        limits=limits,
        use_critic=False,
    )


def _names(events) -> list[str]:
    return [type(event).__name__ for event in events]


def _dump(events) -> str:
    return " ".join(event.model_dump_json() for event in events)


def test_arun_keeps_using_achat():
    search = ToolCall(id="c1", name="search_corpus", arguments='{"query": "price"}')
    llm = ScriptedStream(
        [
            [LlmReply(content=None, tool_calls=[search], tokens_in=1, tokens_out=1)],
            [LlmReply(content="The price is $1.", tool_calls=[], tokens_in=1, tokens_out=1)],
        ]
    )

    class ChatOnly(ScriptedStream):
        async def achat(self, messages, specs) -> LlmReply:
            self.chat_calls += 1
            return self._turns.pop(0)[0]

    chat = ChatOnly(
        [
            [LlmReply(content=None, tool_calls=[search], tokens_in=1, tokens_out=1)],
            [LlmReply(content="The price is $1.", tool_calls=[], tokens_in=1, tokens_out=1)],
        ]
    )
    loop = _loop(chat, ImmediateTool())
    trace = asyncio.run(loop.arun("What is the price?"))
    assert trace.stop == "answer"
    assert chat.chat_calls == 2
    assert chat.calls == 0


def test_stream_delta_before_the_model_turn_completes():
    llm = GatedText("The ", LlmReply(content="The price.", tool_calls=[], tokens_in=2, tokens_out=2))
    loop = _loop(llm, ImmediateTool())

    async def body():
        agen = loop.astream("What is the price?")
        try:
            first = await asyncio.wait_for(anext(agen), timeout=1)
            assert isinstance(first, DraftDelta)
            assert first.text == "The "
            assert not llm.release.is_set()
            llm.release.set()
            rest = [event async for event in agen]
            return [first, *rest]
        finally:
            llm.release.set()
            await agen.aclose()

    events = asyncio.run(body())
    assert [event.text for event in events if isinstance(event, DraftDelta)] == ["The "]
    assert not any(isinstance(event, DraftClear) for event in events)
    assert loop.trace is not None
    assert loop.trace.stop == "answer"
    assert loop.trace.answer == "The price."
    assert loop.trace.ttft_ms == 0


def test_stream_tool_start_while_the_tool_is_blocked():
    call = ToolCall(id="c1", name="search_corpus", arguments='{"query": "secret-query"}')
    llm = ScriptedStream(
        [
            [LlmReply(content=None, tool_calls=[call], tokens_in=3, tokens_out=1)],
            [LlmReply(content="The price is $1.", tool_calls=[], tokens_in=4, tokens_out=2)],
        ]
    )
    tool = GatedTool(text="secret-result")
    loop = _loop(llm, tool)

    async def body():
        agen = loop.astream("What is the price?")
        seen: list = []
        try:
            while True:
                event = await asyncio.wait_for(anext(agen), timeout=1)
                seen.append(event)
                if isinstance(event, ToolStarted):
                    break
            await asyncio.wait_for(tool.started.wait(), timeout=1)
            assert not tool.release.is_set()
            assert not any(isinstance(event, ToolEnded) for event in seen)
            assert seen[-1].id == "c1"
            assert seen[-1].name == "search_corpus"
            assert set(seen[-1].model_dump()) == {"id", "name"}
            tool.release.set()
            rest = [event async for event in agen]
            return seen + rest
        finally:
            tool.release.set()
            await agen.aclose()

    events = asyncio.run(body())
    ended = next(event for event in events if isinstance(event, ToolEnded))
    assert ended.id == "c1"
    assert ended.name == "search_corpus"
    assert ended.status == "ok"
    assert set(ended.model_dump(exclude_none=True)) == {"id", "name", "status"}
    assert "secret-query" not in _dump(events)
    assert "secret-result" not in _dump(events)
    assert loop.trace is not None
    assert loop.trace.answer == "The price is $1."
    assert loop.trace.tool_calls[0].result == "secret-result"
    assert llm.chat_calls == 0
    assert llm.calls == 2


def test_stream_rounds_clear_drafts_around_tools():
    first = ToolCall(id="c1", name="search_corpus", arguments='{"query": "secret-a"}')
    second = ToolCall(id="c2", name="search_corpus", arguments='{"query": "secret-b"}')
    third = ToolCall(id="c3", name="search_corpus", arguments='{"query": "secret-c"}')
    llm = ScriptedStream(
        [
            [
                "Look ",
                LlmReply(content="Look ", tool_calls=[first, second], tokens_in=10, tokens_out=4),
            ],
            [LlmReply(content=None, tool_calls=[third], tokens_in=12, tokens_out=6)],
            ["The price is $1.", LlmReply(content="The price is $1.", tool_calls=[], tokens_in=3, tokens_out=2)],
        ]
    )
    tool = ImmediateTool(text="secret-result")
    session = Session()
    loop = _loop(llm, tool)
    events = asyncio.run(_drain(loop, "What is the price?", session))

    assert _names(events) == [
        "DraftDelta",
        "DraftClear",
        "ToolStarted",
        "ToolEnded",
        "ToolStarted",
        "ToolEnded",
        "ToolStarted",
        "ToolEnded",
        "DraftDelta",
    ]
    assert events[0].text == "Look "
    assert isinstance(events[1], DraftClear)
    assert [(event.id, event.name) for event in events if isinstance(event, ToolStarted)] == [
        ("c1", "search_corpus"),
        ("c2", "search_corpus"),
        ("c3", "search_corpus"),
    ]
    assert [event.status for event in events if isinstance(event, ToolEnded)] == ["ok", "ok", "ok"]
    assert events[-1].text == "The price is $1."
    assert not isinstance(events[-1], DraftClear)
    blob = _dump(events)
    assert "secret-a" not in blob
    assert "secret-result" not in blob
    trace = loop.trace
    assert trace is not None
    assert trace.stop == "answer"
    assert trace.answer == "The price is $1."
    assert trace.tokens_in == 25
    assert trace.tokens_out == 12
    assert len(trace.tool_calls) == 3
    assert [row.status for row in trace.tool_calls] == ["ok", "ok", "ok"]
    assert llm.calls == 3
    assert llm.chat_calls == 0
    assert [message.role for message in session.history] == ["user", "assistant"]
    assert session.history[1].content == "The price is $1."


def test_stream_limit_drops_the_draft_and_does_not_commit():
    call = ToolCall(id="c1", name="search_corpus", arguments='{"query": "secret-query"}')
    llm = ScriptedStream(
        [
            [
                "Looking",
                LlmReply(content="Looking", tool_calls=[call], tokens_in=9, tokens_out=1),
            ],
            [LlmReply(content="Should not run.", tool_calls=[], tokens_in=1, tokens_out=1)],
        ]
    )
    tool = ImmediateTool(text="secret-result")
    session = Session()
    loop = _loop(llm, tool, limits=Limits(max_steps=2))
    events = asyncio.run(_drain(loop, "What is the price?", session))

    assert _names(events) == ["DraftDelta", "DraftClear", "ToolStarted", "ToolEnded"]
    assert "secret-result" not in _dump(events)
    assert "Looking" not in (loop.trace.answer or "")
    trace = loop.trace
    assert trace is not None
    assert trace.stop == "max_steps"
    assert trace.answer is not None
    assert trace.answer.startswith("Partial answer: stopped by max_steps.")
    assert "secret-result" in trace.answer
    assert session.history == []
    assert llm.calls == 1


def test_stream_provider_failure_keeps_deltas_and_clears_the_draft():
    class Boom:
        def __init__(self) -> None:
            self.chat_calls = 0

        async def achat(self, messages, specs) -> LlmReply:
            self.chat_calls += 1
            return LlmReply(content="second answer", tool_calls=[], tokens_in=1, tokens_out=1)

        async def astream(self, messages, specs):
            yield "Hi"
            raise RuntimeError("provider down")

    llm = Boom()
    session = Session()
    loop = _loop(llm, ImmediateTool())

    async def body():
        seen = []
        with pytest.raises(RuntimeError, match="provider down"):
            async for event in loop.astream("What is the price?", session):
                seen.append(event)
        return seen

    events = asyncio.run(body())
    assert _names(events) == ["DraftDelta", "DraftClear"]
    assert events[0].text == "Hi"
    assert loop.trace is None
    assert session.history == []
    assert llm.chat_calls == 0


def test_stream_cancel_during_the_model_is_not_a_provider_failure():
    llm = GatedText("Hel", LlmReply(content="Hello", tool_calls=[], tokens_in=1, tokens_out=1))
    session = Session()
    loop = _loop(llm, ImmediateTool())

    async def body():
        agen = loop.astream("What is the price?", session)
        saw = asyncio.Event()

        async def read():
            async for event in agen:
                assert isinstance(event, DraftDelta)
                assert event.text == "Hel"
                saw.set()

        task = asyncio.create_task(read())
        try:
            await asyncio.wait_for(saw.wait(), timeout=1)
            assert not llm.closed
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert llm.closed
            assert loop.trace is None
            assert session.history == []
        finally:
            llm.release.set()
            if not task.done():
                task.cancel()
            await agen.aclose()

    asyncio.run(body())


def test_stream_cancel_during_the_tool_cancels_the_tool():
    call = ToolCall(id="c1", name="search_corpus", arguments='{"query": "price"}')
    llm = ScriptedStream(
        [[LlmReply(content=None, tool_calls=[call], tokens_in=1, tokens_out=1)]]
    )
    tool = GatedTool()
    session = Session()
    loop = _loop(llm, tool)

    async def body():
        agen = loop.astream("What is the price?", session)
        saw = asyncio.Event()
        seen: list = []

        async def read():
            async for event in agen:
                seen.append(event)
                if isinstance(event, ToolStarted):
                    saw.set()

        task = asyncio.create_task(read())
        try:
            await asyncio.wait_for(saw.wait(), timeout=1)
            await asyncio.wait_for(tool.started.wait(), timeout=1)
            assert not tool.release.is_set()
            assert not any(isinstance(event, ToolEnded) for event in seen)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            tool.release.set()
            if not task.done():
                task.cancel()
            await agen.aclose()
        assert tool.cancelled
        assert loop.trace is None
        assert session.history == []

    asyncio.run(body())


def test_stream_confirm_pauses_without_tool_progress():
    call = ToolCall(id="c1", name="request_more_details", arguments='{"title": "secret-title"}')
    llm = ScriptedStream(
        [["Note ", LlmReply(content="Note ", tool_calls=[call], tokens_in=2, tokens_out=1)]]
    )
    tool = IdleTool()
    loop = _loop(
        llm,
        tool,
        guard=Guard("confirm", {"request_more_details"}),
        models={"request_more_details": _Title},
    )

    async def body():
        return [event async for event in loop.astream("File it.")]

    events = asyncio.run(body())
    assert _names(events) == ["DraftDelta", "DraftClear"]
    assert "secret-title" not in _dump(events)
    assert tool.calls == 0
    trace = loop.trace
    assert trace is not None
    assert trace.stop == "confirm"
    assert trace.answer is None
    assert loop.pending is not None
    assert loop.pending.name == "request_more_details"
    checkpoint = loop.export_checkpoint()
    assert checkpoint.pending_call is not None
    assert checkpoint.pending_call.name == "request_more_details"
    assert checkpoint.ttft_ms == 0
    assert checkpoint.unverified is False


def test_session_stream_publishes_the_trace_beside_the_events():
    llm = ScriptedStream(
        [["The price is $1.", LlmReply(content="The price is $1.", tool_calls=[], tokens_in=2, tokens_out=2)]]
    )
    holder: dict = {}

    def start() -> AgentLoop:
        holder["loop"] = _loop(llm, ImmediateTool())
        return holder["loop"]

    agent = AgentSession(start, set())

    async def body():
        events = [event async for event in agent.astream("What is the price?")]
        return events

    events = asyncio.run(body())
    assert _names(events) == ["DraftDelta"]
    assert all(not isinstance(event, Trace) for event in events)
    assert agent.trace is holder["loop"].trace
    assert agent.trace is not None
    assert agent.trace.stop == "answer"
    assert agent.trace.answer == "The price is $1."
    assert agent.pending is None


async def _drain(loop: AgentLoop, question: str, session: Session | None = None):
    return [event async for event in loop.astream(question, session)]
