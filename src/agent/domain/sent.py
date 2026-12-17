"""One sent row. Public API: `Sent`.

A finished Allow stores the listing, the tool name, and the confirmed arguments.
The broker cannot reply or close it. This is not the ticket ledger.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict


class Sent(BaseModel):
    """A read-only record for the owning broker."""

    model_config = ConfigDict(extra="forbid")

    listing_id: str
    tool: str
    arguments: dict[str, Any]
