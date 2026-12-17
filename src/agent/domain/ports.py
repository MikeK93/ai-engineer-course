"""Ports. Public API: `LlmPort`, `ToolPort`, `AsyncLlmPort`, `AsyncToolPort`, `Clock`, `CorpusHit`, `CorpusIndex`, `LedgerPort`, `MemoryStorePort`, `JobQueuePort`, `UserStore`, `ListingStore`, `EventStore`, `WatchlistStore`, `SentStore`.

`LlmPort`, `ToolPort`, and `Clock` are what the loop calls. `AsyncLlmPort` and
`AsyncToolPort` are the HTTP path. They are a second protocol: a sync fake is
not an async port. `CorpusIndex` is the open corpus the search adapter calls.
`LedgerPort` stores one record per key. `MemoryStorePort` loads and saves the
memory document (JSON I/O stays in adapters). `aload` / `asave` are the async
pair; sync `load` / `save` stay for the CLI. `JobQueuePort` enqueues a job id
for run or resume; adapters own Redis/arq. A test fake stands in for each of
them. `EventStore` keeps guardrail events. It is not the gateway trace.
`WatchlistStore` saves an investor's listing ids.
`SentStore` keeps a finished Allow. It is not the ticket ledger.
"""

from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from src.agent.domain.guardrail import GuardrailEvent
from src.agent.domain.listing import Listing, Source
from src.agent.domain.sent import Sent
from src.agent.domain.types import LlmReply, Message, ToolOutcome
from src.agent.domain.user import User
from src.agent.domain.watchlist import Watch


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


@runtime_checkable
class UserStore(Protocol):
    """Users by id and by username. The password and the raw key stay out of this port."""

    def save(self, user: User) -> None:
        """Insert `user`. A duplicate id or username is an error."""

    def by_id(self, user_id: str) -> User | None:
        """The user with this id, or None."""

    def by_username(self, username: str) -> User | None:
        """The user with this username, or None."""

    def has_admin(self) -> bool:
        """True when any stored user has the Admin role."""

    def all(self) -> list[User]:
        """Every account, by username. Callers leave the password and key hash off the wire."""

    def set_password(self, user_id: str, password_salt: str, password_hash: str) -> bool:
        """Replace the salt and hash for `user_id`. False when that id is missing."""


@runtime_checkable
class ListingStore(Protocol):
    """Listings for one catalog. Unpublished rows stay on the owning broker's list."""

    def save_listing(self, listing: Listing) -> None:
        """Insert or replace `listing`."""

    def listing(self, listing_id: str) -> Listing | None:
        """The listing with this id, or None."""

    def for_broker(self, broker_id: str) -> list[Listing]:
        """Every listing this broker owns, published or not."""

    def catalog(self) -> list[Listing]:
        """Published listings."""

    def save_source(self, source: Source) -> None:
        """Insert or replace one source document."""

    def source(self, source_id: str) -> Source | None:
        """The source with this id, or None."""

    def delete_source(self, source_id: str) -> None:
        """Delete the source and the listings drawn from it."""

    def sources_for(self, broker_id: str) -> list[Source]:
        """Sources this broker submitted."""


@runtime_checkable
class EventStore(Protocol):
    """Guardrail events. Not the gateway trace and not the metrics latency file."""

    def append(self, event: GuardrailEvent) -> None:
        """Store `event`."""

    def all(self) -> list[GuardrailEvent]:
        """Events in append order."""


@runtime_checkable
class WatchlistStore(Protocol):
    """Saved listings for one investor. One pair is one row."""

    def save(self, investor_id: str, listing_id: str) -> None:
        """Save the pair. A second save of the same pair leaves one row."""

    def remove(self, investor_id: str, listing_id: str) -> None:
        """Drop the pair. A missing pair stays missing."""

    def for_investor(self, investor_id: str) -> list[Watch]:
        """That investor's rows, ordered by listing id."""

    def count_saves(self, listing_id: str) -> int:
        """Investors who currently have this listing saved. One pair is one save."""


@runtime_checkable
class SentStore(Protocol):
    """Finished Allows for the owning broker. Not the ticket ledger."""

    def append(self, row: Sent) -> None:
        """Store one row."""

    def for_listing(self, listing_id: str) -> list[Sent]:
        """Rows for this listing, in append order."""
