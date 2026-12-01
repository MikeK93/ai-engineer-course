"""Public API: `SearchHit`, `format_hits`. One corpus hit and its JSON text, shared by the MCP server and the agent."""

import json

from pydantic import BaseModel, ConfigDict


class SearchHit(BaseModel):
    """One corpus hit the model may quote.

    `version_of` / `replaces` are omitted from JSON when the chunk is not versioned.
    """

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    source: str
    section: str
    as_of: str
    text: str
    version_of: str | None = None
    replaces: str | None = None


def format_hits(hits: list[SearchHit]) -> str:
    """JSON array of every hit. Absent version fields are left out."""
    return json.dumps([hit.model_dump(exclude_none=True) for hit in hits])
