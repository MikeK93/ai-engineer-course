"""Guardrail events. Public API: `record_event`, `note_turn`, `read_events`, `broker_events`.

The question passes through `mask_pii`. Phrase checks stay in `injection.py`.
"""

from datetime import datetime

from src.agent.core.pii_mask import mask_pii
from src.agent.domain.guardrail import GuardrailEvent


def record_event(
    store,
    *,
    time: datetime,
    kind: str,
    listing_id: str | None,
    outcome: str,
    question: str,
    session_id: str | None,
) -> GuardrailEvent:
    """Append one event. Email, phone, and ІПН in `question` are masked first."""
    event = GuardrailEvent(
        time=time,
        kind=kind,
        listing_id=listing_id,
        outcome=outcome,
        question=mask_pii(question),
        session_id=session_id,
    )
    store.append(event)
    return event


def note_turn(
    store,
    *,
    time: datetime,
    raw: str,
    masked: str,
    blocked: bool,
    listing_id: str | None,
    session_id: str | None,
) -> None:
    """Record a rejected injection or a mask. A clean question writes nothing."""
    if blocked:
        record_event(
            store,
            time=time,
            kind="injection",
            listing_id=listing_id,
            outcome="rejected",
            question=raw,
            session_id=session_id,
        )
        return
    if masked != raw:
        record_event(
            store,
            time=time,
            kind="pii",
            listing_id=listing_id,
            outcome="masked",
            question=raw,
            session_id=session_id,
        )


def read_events(store, role: str) -> list[GuardrailEvent]:
    """Admin reads every event, including one with no listing. Other roles read none here."""
    if role != "Admin":
        return []
    return store.all()


def broker_events(events, listings, broker_id: str) -> list[dict]:
    """Time, kind, listing, and outcome for this broker's listings.

    Question text and the session stay off. An event with no listing stays off.
    """
    owned = {row.id for row in listings.for_broker(broker_id)}
    view = []
    for event in events.all():
        if event.listing_id not in owned:
            continue
        view.append(
            {
                "time": event.time.isoformat(),
                "kind": event.kind,
                "listing_id": event.listing_id,
                "outcome": event.outcome,
            }
        )
    return view
