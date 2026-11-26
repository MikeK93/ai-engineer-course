"""Fakes for the three ports. The real adapters arrive in later tasks."""

from src.agent.domain.ports import Clock, LlmPort, ToolPort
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


def test_fakes_implement_each_port():
    llm = FakeLlm()
    tools = FakeTools()
    clock = FakeClock()
    assert isinstance(llm, LlmPort)
    assert isinstance(tools, ToolPort)
    assert isinstance(clock, Clock)
    assert llm.chat([], []).content == "ok"
    assert tools.call("calculate", {"expression": "1+1"}, clock.now()).text == "calculate"
    assert clock.now() == 0.0
