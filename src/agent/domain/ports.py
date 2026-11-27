"""Ports. Public API: `LlmPort`, `ToolPort`, `Clock`, `CorpusHit`, `CorpusIndex`.

`LlmPort`, `ToolPort`, and `Clock` are what the loop calls. `CorpusIndex` is the
open corpus the search adapter calls. A test fake stands in for each of them.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from src.agent.domain.types import LlmReply, Message, ToolOutcome


@runtime_checkable
class LlmPort(Protocol):
    def chat(self, messages: list[Message], specs: list[dict[str, Any]]) -> LlmReply:
        """One model call. `specs` are the function specs for this request."""


@runtime_checkable
class ToolPort(Protocol):
    def call(self, name: str, args: dict[str, Any], deadline: float) -> ToolOutcome:
        """Run one tool. `deadline` is an absolute time from `Clock.now`."""


@runtime_checkable
class Clock(Protocol):
    def now(self) -> float:
        """Monotonic seconds. Subtract two readings to measure a run."""


@runtime_checkable
class CorpusHit(Protocol):
    """One stored chunk. The search adapter reads `chunk`."""

    chunk: Mapping[str, Any]


@runtime_checkable
class CorpusIndex(Protocol):
    """An index that is already open. `search` does not open or close it."""

    def search(self, query: str, k: int) -> Sequence[CorpusHit]:
        """One query. `k` is how many hits to return."""

    def close(self) -> None:
        """Release the index. The owner calls this when it is finished."""
