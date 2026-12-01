"""Public API: `SearchHit` and `format_hits` (re-exported from `src.contracts`), `SearchHits`, `SearchArgs`, `SEARCH_CORPUS`, `search_corpus`, `format_hits`, `run_search`.

`SearchHit` is one corpus hit the agent may quote. `SearchHits` is every hit from one search.
`search_corpus` maps an already-open `CorpusIndex` to hits. It does not open or close.
`run_search` turns a search callable plus args into the JSON `ToolOutcome` the model sees.
Optional `property` biases the query (same contract as the MCP server). Descriptions live in `prompts/agent/`.
"""

from collections.abc import Callable, Mapping

from pydantic import Field, RootModel

from src.agent.domain.ports import CorpusIndex
from src.agent.domain.types import ToolOutcome
from src.agent.tools.registry import Args, ToolSpec
from src.contracts.search_hit import SearchHit, format_hits
from src.contracts.search_query import with_property_focus


class SearchHits(RootModel[list[SearchHit]]):
    """Every hit from one search. An extra or renamed field on a hit is rejected."""


class SearchArgs(Args):
    query: str = Field(min_length=1)
    property: str | None = Field(default=None, min_length=1)
    k: int = Field(default=5, ge=1, le=20)


SEARCH_CORPUS = ToolSpec(
    name="search_corpus",
    args_model=SearchArgs,
    tool_result=SearchHits,
    safe=True,
    side_effect=False,
    untrusted=True,
    provides_evidence=True,
)


def search_corpus(index: CorpusIndex, query: str, *, k: int = 5) -> list[SearchHit]:
    """Map one search on an already-open index to `SearchHit`. Does not open or close."""
    return [_hit(hit.chunk) for hit in index.search(query, k)]


def run_search(search: Callable[[str, int], list[SearchHit]], args: dict) -> ToolOutcome:
    """Run the bound search and return the JSON hit array as text."""
    k = int(args.get("k", 5))
    query = with_property_focus(str(args["query"]), args.get("property"))
    hits = search(query, k)
    return ToolOutcome(text=format_hits(hits), status="ok")


def _hit(chunk: Mapping[str, object]) -> SearchHit:
    version_of = chunk.get("version_of") or None
    replaces = chunk.get("replaces") or None
    return SearchHit(
        chunk_id=str(chunk["chunk_id"]),
        source=str(chunk["source"]),
        section=str(chunk.get("section") or ""),
        as_of=str(chunk.get("as_of") or ""),
        text=str(chunk.get("text") or ""),
        version_of=str(version_of) if version_of else None,
        replaces=str(replaces) if replaces else None,
    )
