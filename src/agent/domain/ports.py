"""Ports the loop will call. Public API: `LlmPort`, `ToolPort`, `Clock`.

Each port is a Protocol. A test fake stands in until the litellm client, the local
tool port, and the monotonic clock are added.
"""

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
