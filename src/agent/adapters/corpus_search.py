"""Corpus index edge. Public API: `CorpusIndex`, `open_index`.

`CorpusIndex` adapts the HW02 retriever: rerank search and the default filters.
`search_ms` is the retrieve time and `rerank_ms` is the cross-encoder time.
`open_index` opens that index once. App wiring owns close and reopen.
Chunk fields stay on the domain `CorpusHit` shape so tools can map them to `SearchHit`.
This is the only agent module that imports `src.rag` for search.
Phase 5 moves the open into the MCP server; the host stops calling this.
"""

import time

from src.agent.domain import ports
from src.rag.config import IndexPaths
from src.rag.index import Filters
from src.rag.retrieve import Retriever, load_retriever


class CorpusIndex:
    """The HW02 retriever adapted to `search` and `close`. `close` is explicit."""

    def __init__(self, retriever: Retriever) -> None:
        self._retriever = retriever
        self._closed = False
        self.search_ms = 0
        self.rerank_ms = 0

    def search(self, query: str, k: int):
        """Rerank search with the default filters. Leaves the retriever open."""
        hits, self.search_ms, self.rerank_ms = _timed_rerank(
            self._retriever, query, filters=Filters(), k=k
        )
        return hits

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


def _timed_rerank(retriever, query: str, *, filters, k: int):
    """Time retrieve and rerank separately. The retriever is called with config `rerank`."""
    rerank_ms = 0
    reranker = getattr(retriever, "reranker", None)
    original = getattr(reranker, "rerank", None) if reranker is not None else None

    def timed(*args, **kwargs):
        nonlocal rerank_ms
        started = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            rerank_ms += int((time.perf_counter() - started) * 1000)

    if original is not None:
        reranker.rerank = timed
    started = time.perf_counter()
    try:
        hits = retriever.search(query, "rerank", filters=filters, k=k)
    finally:
        if original is not None:
            reranker.rerank = original
    total = int((time.perf_counter() - started) * 1000)
    return hits, max(0, total - rerank_ms), rerank_ms
