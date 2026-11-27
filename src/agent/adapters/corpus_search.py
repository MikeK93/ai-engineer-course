"""Corpus index edge. Public API: `CorpusIndex`, `open_index`.

`CorpusIndex` adapts the HW02 retriever: hybrid search and the default filters.
`open_index` opens that index once. App wiring owns close and reopen.
Chunk fields stay on the domain `CorpusHit` shape so tools can map them to `SearchHit`.
This is the only agent module that imports `src.rag` for search.
Phase 5 moves the open into the MCP server; the host stops calling this.
"""

from src.agent.domain import ports
from src.rag.config import IndexPaths
from src.rag.index import Filters
from src.rag.retrieve import Retriever, load_retriever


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


def _quiet(_message: str) -> None:
    return None
