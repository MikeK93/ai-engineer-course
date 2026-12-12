"""Async executor. A slow acall is cancelled; bad arguments stay text."""

import asyncio

from pydantic import BaseModel, ConfigDict

from src.agent.core.executor import Executor
from src.agent.domain.types import ToolCall, ToolOutcome


class PriceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price: float


class _Clock:
    def now(self) -> float:
        return 0.0


class Slow:
    def __init__(self) -> None:
        self.cancelled = False

    async def acall(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return ToolOutcome(text="late", status="ok")


def test_timeout_cancels_slow_acall():
    tools = Slow()
    executor = Executor(
        {"quote": PriceArgs},
        tools,
        _Clock(),
        deadline=60,
        max_call_seconds=0.05,
    )
    outcome, _attempts = asyncio.run(
        executor.aexecute(ToolCall(id="c1", name="quote", arguments='{"price": 1}'))
    )
    assert tools.cancelled is True
    assert outcome is not None
    assert outcome.status == "error"
    assert "timed out" in outcome.text


def test_bad_json_is_still_text():
    executor = Executor({"quote": PriceArgs}, Slow(), _Clock(), deadline=60)
    outcome, attempts = asyncio.run(
        executor.aexecute(ToolCall(id="c1", name="quote", arguments="not-json"))
    )
    assert attempts == []
    assert outcome is not None
    assert outcome.status == "error"
    assert "JSON" in outcome.text
