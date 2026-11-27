"""Public API: `SearchHit`, `SearchHits`, `SearchArgs`, `SEARCH_CORPUS`, `search_corpus`, `format_hits`, `run_search`.

`SearchHit` is one corpus hit the agent may quote. `SearchHits` is every hit from one search.
`search_corpus` maps an already-open `CorpusIndex` to hits. It does not open or close.
`run_search` turns a search callable plus args into the JSON `ToolOutcome` the model sees.
Descriptions live in `prompts/agent/`.
"""

import json
from collections.abc import Callable, Mapping

from pydantic import BaseModel, ConfigDict, Field, RootModel

from src.agent.domain.ports import CorpusIndex
from src.agent.domain.types import ToolOutcome
from src.agent.tools.registry import Args, ToolSpec


class SearchHit(BaseModel):
    """Fields a search answer may quote. Unknown or renamed fields are rejected."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    source: str
    section: str
    as_of: str
    text: str


class SearchHits(RootModel[list[SearchHit]]):
    """Every hit from one search. An extra or renamed field on a hit is rejected."""


class SearchArgs(Args):
    query: str = Field(min_length=1)
    k: int = Field(default=5, ge=1, le=20)


SEARCH_CORPUS = ToolSpec(
    name="search_corpus",
    args_model=SearchArgs,
    tool_result=SearchHits,
    safe=True,
    side_effect=False,
)


def search_corpus(index: CorpusIndex, query: str, *, k: int = 5) -> list[SearchHit]:
    """Map one search on an already-open index to `SearchHit`. Does not open or close."""
    return [_hit(hit.chunk) for hit in index.search(query, k)]


def format_hits(hits: list[SearchHit]) -> str:
    """JSON array of every hit. The schema check reads this text."""
    return json.dumps([hit.model_dump() for hit in hits])


def run_search(search: Callable[[str, int], list[SearchHit]], args: dict) -> ToolOutcome:
    """Run the bound search and return the JSON hit array as text."""
    k = int(args.get("k", 5))
    hits = search(str(args["query"]), k)
    return ToolOutcome(text=format_hits(hits), status="ok")


def _hit(chunk: Mapping[str, object]) -> SearchHit:
    return SearchHit(
        chunk_id=str(chunk["chunk_id"]),
        source=str(chunk["source"]),
        section=str(chunk.get("section") or ""),
        as_of=str(chunk.get("as_of") or ""),
        text=str(chunk.get("text") or ""),
    )
