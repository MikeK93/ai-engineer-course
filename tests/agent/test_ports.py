"""Fakes for the ports. The real adapters arrive in later tasks."""

import asyncio

from src.agent.domain.ports import (
    AsyncLlmPort,
    AsyncToolPort,
    Clock,
    CorpusIndex,
    LedgerPort,
    LlmPort,
    ToolPort,
)
from src.agent.domain.types import LlmReply, Message, ToolOutcome


class FakeLlm:
    def chat(self, messages: list[Message], specs: list[dict]) -> LlmReply:
        return LlmReply(content="ok", tool_calls=[], tokens_in=1, tokens_out=1)


class FakeTools:
    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        return ToolOutcome(text=name, status="ok")


class FakeClock:
    def now(self) -> float:
        return 0.0


class _Chunk:
    def __init__(self, chunk: dict) -> None:
        self.chunk = chunk


class FakeIndex:
    def __init__(self) -> None:
        self.closed = False

    def search(self, query: str, k: int) -> list[_Chunk]:
        return [_Chunk({"chunk_id": query, "text": str(k)})]

    def close(self) -> None:
        self.closed = True


def test_fakes_implement_each_port():
    llm = FakeLlm()
    tools = FakeTools()
    clock = FakeClock()
    index = FakeIndex()
    assert isinstance(llm, LlmPort)
    assert isinstance(tools, ToolPort)
    assert isinstance(clock, Clock)
    assert isinstance(index, CorpusIndex)
    assert llm.chat([], []).content == "ok"
    assert tools.call("calculate", {"expression": "1+1"}, clock.now()).text == "calculate"
    assert clock.now() == 0.0
    assert index.search("rent", 1)[0].chunk["chunk_id"] == "rent"
    index.close()
    assert index.closed is True


class FakeLedger:
    def __init__(self) -> None:
        self.records: list[dict] = []

    def append(self, record: dict) -> None:
        self.records.append(dict(record))

    def find(self, key: str) -> dict | None:
        for item in self.records:
            if item.get("key") == key:
                return dict(item)
        return None


class FakeAsyncLlm:
    async def achat(self, messages: list[Message], specs: list[dict]) -> LlmReply:
        return LlmReply(content="ok", tool_calls=[], tokens_in=1, tokens_out=1)

    async def astream(self, messages: list[Message], specs: list[dict]):
        yield "ok"
        yield LlmReply(content="ok", tool_calls=[], tokens_in=1, tokens_out=1)


class FakeAsyncTools:
    async def acall(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        return ToolOutcome(text=name, status="ok")


def test_async_fakes_are_a_second_protocol():
    llm = FakeAsyncLlm()
    tools = FakeAsyncTools()
    assert isinstance(llm, AsyncLlmPort)
    assert isinstance(tools, AsyncToolPort)
    assert not isinstance(llm, LlmPort)
    assert not isinstance(tools, ToolPort)
    assert not isinstance(FakeLlm(), AsyncLlmPort)
    assert not isinstance(FakeTools(), AsyncToolPort)
    reply = asyncio.run(llm.achat([], []))
    assert reply.content == "ok"
    outcome = asyncio.run(tools.acall("calculate", {}, 0.0))
    assert outcome.text == "calculate"


def test_fake_ledger_satisfies_the_port():
    ledger = FakeLedger()
    assert isinstance(ledger, LedgerPort)
    assert ledger.find("missing") is None
    ledger.append({"key": "k1", "title": "Call"})
    assert ledger.find("k1") == {"key": "k1", "title": "Call"}
    assert len(ledger.records) == 1
