"""Public API: `IndexBackend`, `IndexUnavailable`. The HW02 index behind the server's `SearchBackend`.

Opens the index once, in the server process. This is the only server module that imports `src.rag`.
Embedded Qdrant allows one process per index folder, so a second server (or the agent's own
server while another one runs) gets an `IndexUnavailable` that says the index is locked.
A missing or empty folder is reported, not created.
"""

from pathlib import Path

from src.contracts.search_hit import SearchHit
from src.rag.config import IndexPaths
from src.rag.index import Filters
from src.rag.retrieve import load_retriever

ROOT = Path(__file__).resolve().parents[2]


class IndexUnavailable(RuntimeError):
    """The index cannot be opened. The text says why and what to do."""


class IndexBackend:
    """Hybrid search on the HW02 index at `index_dir` (the default location, under the repo, when None).

    A relative `index_dir` is resolved against the repo root, not the working directory.
    """

    def __init__(self, index_dir: Path | None = None) -> None:
        if index_dir is not None and not index_dir.is_absolute():
            index_dir = ROOT / index_dir
        paths = IndexPaths() if index_dir is None else IndexPaths(index=index_dir)
        _require_built(paths)
        try:
            self._retriever = load_retriever(paths, log=lambda _message: None)
        except RuntimeError as exc:
            if "already accessed" not in str(exc):
                raise
            raise IndexUnavailable(
                f"index is locked: {paths.index} is open in another process. Embedded Qdrant allows one "
                "process per index. Stop the other corpus server or agent that uses it, then retry."
            ) from None

    def search(
        self, query: str, k: int, *, doc_types: tuple[str, ...] | None, as_of_min: str | None
    ) -> list[SearchHit]:
        found = self._retriever.search(
            query, "hybrid", filters=Filters(doc_types=doc_types, as_of_min=as_of_min), k=k
        )
        return [_hit(hit.chunk) for hit in found]


def _require_built(paths: IndexPaths) -> None:
    index = paths.index
    if not index.is_dir() or not any(index.iterdir()):
        raise IndexUnavailable(
            f"index not found: {index} is missing or empty. Build it with `python main.py index` "
            "(after `ingest` and `chunk`), or `python main.py rag-all`, or set CORPUS_INDEX_DIR."
        )
    if not paths.chunks.is_file():
        raise IndexUnavailable(
            f"chunks not found: {paths.chunks}. Build them with `python main.py chunk` (after `ingest`)."
        )


def _hit(chunk) -> SearchHit:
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
