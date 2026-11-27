"""Executor turns a bad tool call into text. Failures must not raise."""

import threading
import time

from pydantic import BaseModel, ConfigDict

from src.agent.core.executor import Executor
from src.agent.domain.types import ToolCall, ToolOutcome


class PriceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price: float


class OkTools:
    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        return ToolOutcome(text="ok", status="ok")


def _executor() -> Executor:
    return Executor({"quote": PriceArgs}, OkTools(), FrozenClock(0.0), deadline=60)


def _call(name: str, arguments: str) -> ToolCall:
    return ToolCall(id="c1", name=name, arguments=arguments)


def test_unknown_tool_is_an_error_outcome():
    outcome = _executor().execute(_call("weather", "{}"))
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "weather" in outcome.text


def test_broken_json_is_an_error_outcome():
    outcome = _executor().execute(_call("quote", '{"price": '))
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "JSON" in outcome.text


def test_validation_error_names_the_field():
    outcome = _executor().execute(_call("quote", '{"price": "nope"}'))
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "price" in outcome.text


class FrozenClock:
    def __init__(self, now: float) -> None:
        self._now = now

    def now(self) -> float:
        return self._now


def test_tool_exception_is_error_text():
    seen: list[tuple[str, dict]] = []

    class Boom:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            seen.append((name, args))
            raise RuntimeError("boom")

    executor = Executor({"quote": PriceArgs}, Boom(), FrozenClock(0.0), deadline=60)
    outcome = executor.execute(_call("quote", '{"price": 1}'))
    assert seen == [("quote", {"price": 1.0})]
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "boom" in outcome.text


def test_sleeping_tool_times_out_inside_the_deadline():
    started_tool = threading.Event()

    class Slow:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            started_tool.set()
            time.sleep(2)
            return ToolOutcome(text="late", status="ok")

    executor = Executor({"quote": PriceArgs}, Slow(), FrozenClock(100.0), deadline=100.2)
    started = time.perf_counter()
    outcome = executor.execute(_call("quote", '{"price": 1}'))
    elapsed = time.perf_counter() - started
    assert started_tool.is_set()
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "timed out" in outcome.text
    assert elapsed < 1.5
