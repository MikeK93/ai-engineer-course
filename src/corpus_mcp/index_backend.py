"""Public API: `IndexBackend`. The HW02 index behind the server's `SearchBackend`.

Opens the index once, in the server process. This is the only server module that imports `src.rag`.
"""

from pathlib import Path

from src.contracts.search_hit import SearchHit
from src.rag.config import IndexPaths
from src.rag.index import Filters
from src.rag.retrieve import load_retriever


class IndexBackend:
    """Hybrid search on the HW02 index at `index_dir` (default location when None)."""

    def __init__(self, index_dir: Path | None = None) -> None:
        paths = IndexPaths() if index_dir is None else IndexPaths(index=index_dir)
        self._retriever = load_retriever(paths, log=lambda _message: None)

    def search(
        self, query: str, k: int, *, doc_types: tuple[str, ...] | None, as_of_min: str | None
    ) -> list[SearchHit]:
        found = self._retriever.search(
            query, "hybrid", filters=Filters(doc_types=doc_types, as_of_min=as_of_min), k=k
        )
        return [_hit(hit.chunk) for hit in found]


def _hit(chunk) -> SearchHit:
    return SearchHit(
        chunk_id=str(chunk["chunk_id"]),
        source=str(chunk["source"]),
        section=str(chunk.get("section") or ""),
        as_of=str(chunk.get("as_of") or ""),
        text=str(chunk.get("text") or ""),
    )
