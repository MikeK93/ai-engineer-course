"""Ports. Public API: `LlmPort`, `ToolPort`, `Clock`, `CorpusHit`, `CorpusIndex`, `LedgerPort`, `MemoryStorePort`.

`LlmPort`, `ToolPort`, and `Clock` are what the loop calls. `CorpusIndex` is the
open corpus the search adapter calls. `LedgerPort` stores one record per key.
`MemoryStorePort` loads and saves the memory document (JSON I/O stays in adapters).
A test fake stands in for each of them.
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


@runtime_checkable
class LedgerPort(Protocol):
    """Append-only store. `find` reads the record whose `key` field matches."""

    def append(self, record: Mapping[str, Any]) -> None:
        """Store `record`. The record carries its own `key`."""

    def find(self, key: str) -> Mapping[str, Any] | None:
        """The stored record for `key`, or None when that key is absent."""


@runtime_checkable
class MemoryStorePort(Protocol):
    """Durable memory document. Core owns rules; adapters own JSON I/O."""

    def load(self) -> dict[str, Any]:
        """The whole store payload, or `{}` when nothing is stored yet."""

    def save(self, data: Mapping[str, Any]) -> None:
        """Replace the store payload."""
