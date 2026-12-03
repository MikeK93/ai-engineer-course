"""Retrieved citation evidence for one request. Public API: `Evidence`."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Evidence:
    """Chunk ids the model may cite, plus S-labels assigned in merge order.

    `order` is first-seen id sequence used when assigning labels on merge.
    """

    chunk_ids: frozenset[str] = frozenset()
    labels: dict[str, str] = field(default_factory=dict)
    order: tuple[str, ...] = ()

    @property
    def searched(self) -> bool:
        """True when at least one chunk id was collected this turn."""
        return bool(self.chunk_ids)

    def merge(self, other: Evidence) -> Evidence:
        """Union ids; keep existing labels; assign `S{n}` for newly added ids in `other.order`."""
        if not other.chunk_ids:
            return self
        labels = dict(self.labels)
        seen = set(self.chunk_ids)
        ordered = list(self.order)
        for cid in other.order:
            if cid in seen:
                continue
            seen.add(cid)
            ordered.append(cid)
            labels[f"S{len(labels) + 1}"] = cid
        for cid in other.chunk_ids:
            if cid in seen:
                continue
            seen.add(cid)
            ordered.append(cid)
            labels[f"S{len(labels) + 1}"] = cid
        return Evidence(chunk_ids=frozenset(ordered), labels=labels, order=tuple(ordered))
