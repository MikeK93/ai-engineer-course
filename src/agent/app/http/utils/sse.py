"""SSE bytes for a live run. Public API: `frame`, `map_event`, `terminal`, `HEARTBEAT`, `SSE_HEADERS`.

Event names come from `output_check`. Heartbeats are comments, not events.
"""

import json

from src.agent.core.output_check import finish_events, sse_event
from src.agent.domain.stream import DraftClear, DraftDelta, StreamEvent, ToolEnded, ToolStarted

HEARTBEAT = ": heartbeat\n\n"

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}


def frame(kind: str, payload: dict) -> str:
    """One server-sent event. Unknown kinds are rejected."""
    name, body = sse_event(kind, payload)
    return f"event: {name}\ndata: {json.dumps(body)}\n\n"


def map_event(event: StreamEvent) -> str:
    """Domain progress as one SSE frame. Arguments and results stay off the wire."""
    if isinstance(event, DraftDelta):
        return frame("draft_delta", {"text": event.text})
    if isinstance(event, DraftClear):
        return frame("draft_clear", {})
    if isinstance(event, ToolStarted):
        return frame("tool_start", {"id": event.id, "name": event.name})
    if isinstance(event, ToolEnded):
        body: dict = {"id": event.id, "name": event.name, "status": event.status}
        if event.detail:
            body["detail"] = event.detail
        return frame("tool_result", body)
    raise TypeError(type(event).__name__)


def terminal(
    stop: str,
    answer: str | None,
    *,
    unverified: bool = False,
    cached: bool = False,
) -> str:
    """The one frame that ends a finished run."""
    kind, payload = finish_events(stop, answer, unverified=unverified, cached=cached)[0]
    return frame(kind, payload)
