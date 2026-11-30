"""Public API: `SearchHit`, `format_hits`. One corpus hit and its JSON text, shared by the MCP server and the agent."""

import json

from pydantic import BaseModel, ConfigDict


class SearchHit(BaseModel):
    """One corpus hit the model may quote."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    source: str
    section: str
    as_of: str
    text: str


def format_hits(hits: list[SearchHit]) -> str:
    """JSON array of every hit."""
    return json.dumps([hit.model_dump() for hit in hits])
