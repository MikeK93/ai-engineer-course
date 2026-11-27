"""Corpus search. Public API: `SearchHit`, `search_corpus`, `open_index`, `CorpusIndex`.

`search_corpus` reads an index that is already open. It does not open or close.
`CorpusIndex` adapts the HW02 retriever: hybrid search and the default filters.
`open_index` opens that index once. The owner closes it when finished, and
reopens only when an outside caller asks.
Phase 5 moves the open into the MCP server; the host stops calling this.
This is the only agent module that imports `src.rag` for search.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from src.agent.domain import ports
from src.rag.config import IndexPaths
from src.rag.index import Filters
from src.rag.retrieve import Retriever, load_retriever


@dataclass(frozen=True)
class SearchHit:
    """Fields the agent may quote. The rest of the chunk stays in the retriever."""

    chunk_id: str
    source: str
    section: str
    as_of: str
    text: str


def search_corpus(index: ports.CorpusIndex, query: str, *, k: int = 5) -> list[SearchHit]:
    """Map one search on an already-open index to `SearchHit`. Does not open or close."""
    return [_hit(hit.chunk) for hit in index.search(query, k)]


class CorpusIndex:
    """The HW02 retriever adapted to `search` and `close`. `close` is explicit."""

    def __init__(self, retriever: Retriever) -> None:
        self._retriever = retriever
        self._closed = False

    def search(self, query: str, k: int):
        """Hybrid search with the default filters. Leaves the retriever open."""
        return self._retriever.search(query, "hybrid", filters=Filters(), k=k)

    def close(self) -> None:
        """Release the HW02 retriever once."""
        if self._closed:
            return
        self._closed = True
        self._retriever.close()


def open_index() -> ports.CorpusIndex:
    """Open the local HW02 index once. The caller keeps it and closes it."""
    return CorpusIndex(load_retriever(IndexPaths(), log=_quiet))


def _hit(chunk: Mapping[str, object]) -> SearchHit:
    return SearchHit(
        chunk_id=str(chunk["chunk_id"]),
        source=str(chunk["source"]),
        section=str(chunk.get("section") or ""),
        as_of=str(chunk.get("as_of") or ""),
        text=str(chunk.get("text") or ""),
    )


def _quiet(_message: str) -> None:
    return None
