"""Ports. Public API: `LlmPort`, `ToolPort`, `AsyncLlmPort`, `AsyncToolPort`, `Clock`, `CorpusHit`, `CorpusIndex`, `LedgerPort`, `MemoryStorePort`, `JobQueuePort`.

`LlmPort`, `ToolPort`, and `Clock` are what the loop calls. `AsyncLlmPort` and
`AsyncToolPort` are the HTTP path. They are a second protocol: a sync fake is
not an async port. `CorpusIndex` is the open corpus the search adapter calls.
`LedgerPort` stores one record per key. `MemoryStorePort` loads and saves the
memory document (JSON I/O stays in adapters). `aload` / `asave` are the async
pair; sync `load` / `save` stay for the CLI. `JobQueuePort` enqueues a job id
for run or resume; adapters own Redis/arq. A test fake stands in for each of them.
"""

from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from src.agent.domain.types import LlmReply, Message, ToolOutcome


@runtime_checkable
class LlmPort(Protocol):
    def chat(self, messages: list[Message], specs: list[dict[str, Any]]) -> LlmReply:
        """One model call. `specs` are the function specs for this request."""


@runtime_checkable
class AsyncLlmPort(Protocol):
    """Async model calls. `astream` yields content deltas, then one final `LlmReply`."""

    async def achat(self, messages: list[Message], specs: list[dict[str, Any]]) -> LlmReply:
        """One model call. Does not block the event loop."""

    def astream(
        self, messages: list[Message], specs: list[dict[str, Any]]
    ) -> AsyncIterator[str | LlmReply]:
        """Content deltas, then a final `LlmReply`."""


@runtime_checkable
class ToolPort(Protocol):
    def call(self, name: str, args: dict[str, Any], deadline: float) -> ToolOutcome:
        """Run one tool. `deadline` is an absolute time from `Clock.now`."""


@runtime_checkable
class AsyncToolPort(Protocol):
    async def acall(self, name: str, args: dict[str, Any], deadline: float) -> ToolOutcome:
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

    async def aload(self) -> dict[str, Any]:
        """Async load. File stores hide the read off the event loop."""

    async def asave(self, data: Mapping[str, Any]) -> None:
        """Async replace. File stores hide the write off the event loop."""


@runtime_checkable
class JobQueuePort(Protocol):
    """Enqueue a durable job by id. The worker re-reads Redis."""

    async def enqueue_run(self, job_id: str) -> None:
        """Start or continue questions for `job_id`."""

    async def enqueue_resume(self, job_id: str) -> None:
        """Resume after confirm wrote a decision for `job_id`."""
