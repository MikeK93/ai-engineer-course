"""Fakes for the ports. The real adapters arrive in later tasks."""

from src.agent.domain.ports import Clock, CorpusIndex, LlmPort, ToolPort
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
