"""Live progress for one run. Public API: `DraftDelta`, `DraftClear`, `ToolStarted`, `ToolEnded`, `StreamEvent`.

Not a wire format. Deltas are provisional until the loop publishes a `Trace`.
Tool events carry an id, a name, and (when the call has finished) a status.
Arguments, results, and the trace stay off this stream.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class DraftDelta(BaseModel):
    """One piece of provisional answer text."""

    model_config = ConfigDict(extra="forbid")

    text: str


class DraftClear(BaseModel):
    """The active draft is not the answer."""

    model_config = ConfigDict(extra="forbid")


class ToolStarted(BaseModel):
    """A tool call is running. Arguments stay on the trace."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str


class ToolEnded(BaseModel):
    """A tool call finished. `status` only — the result stays on the trace."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    status: str
    detail: str | None = None


StreamEvent = DraftDelta | DraftClear | ToolStarted | ToolEnded
