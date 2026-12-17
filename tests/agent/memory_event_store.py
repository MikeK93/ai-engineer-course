"""In-memory `EventStore` for tests."""

from src.agent.domain.guardrail import GuardrailEvent


class MemoryEventStore:
    """List-backed events. `append` keeps every write."""

    def __init__(self) -> None:
        self.events: list[GuardrailEvent] = []

    def append(self, event: GuardrailEvent) -> None:
        self.events.append(event)

    def all(self) -> list[GuardrailEvent]:
        return list(self.events)
