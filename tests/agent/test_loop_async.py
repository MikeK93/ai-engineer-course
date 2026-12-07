"""AgentLoop.arun with a scripted async model: one tool, then an answer."""

import asyncio

from pydantic import BaseModel, ConfigDict

from src.agent.core.executor import Executor
from src.agent.core.loop import AgentLoop
from src.agent.domain.types import LlmReply, ToolCall, ToolOutcome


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
    trace = asyncio.run(loop.astream("What is the price?"))
    assert trace.stop == "answer"
    assert trace.answer == "The price is 2."
    assert trace.ttft_ms == 50
