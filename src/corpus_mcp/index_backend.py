"""Public API: `IndexBackend`, `IndexUnavailable`, `index_paths_for`. The HW02 index behind the server's `SearchBackend`.

Opens the index once, in the server process. This is the only server module that imports `src.rag`.
Embedded Qdrant allows one process per index folder, so a second server (or the agent's own
server while another one runs) gets an `IndexUnavailable` that says the index is locked.
A missing or empty folder is reported, not created.

`index_hw03` is the poisoned agent index; its vectors were built from
`data/poisoned/chunks.jsonl`. Opening that folder with the HW02 chunks file leaves
fixture ids in Qdrant that BM25/chunks cannot resolve (KeyError on search).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from src.contracts.search_hit import SearchHit
from src.rag.config import IndexPaths
from src.rag.index import Filters
from src.rag.retrieve import load_retriever

ROOT = Path(__file__).resolve().parents[2]
_POISONED_CHUNKS = ROOT / "data" / "poisoned" / "chunks.jsonl"
_POISONED_INDEX_NAME = "index_hw03"


class IndexUnavailable(RuntimeError):
    """The index cannot be opened. The text says why and what to do."""


def index_paths_for(
    index_dir: Path | None = None,
    *,
    chunks: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> IndexPaths:
    """Resolve index + chunks paths for the MCP backend.

    Relative `index_dir` / `chunks` resolve against the repo root. When `chunks` is
    omitted, `CORPUS_CHUNKS` wins if set; otherwise `index_hw03` pairs with
    `data/poisoned/chunks.jsonl`, and every other index keeps the HW02 default chunks.
    """
    source = os.environ if env is None else env
    resolved_index = _resolve(index_dir) if index_dir is not None else None
    if chunks is not None:
        resolved_chunks = _resolve(chunks)
    else:
        raw = (source.get("CORPUS_CHUNKS", "") or "").strip()
        if raw:
            resolved_chunks = _resolve(Path(raw))
        elif resolved_index is not None and resolved_index.name == _POISONED_INDEX_NAME:
            resolved_chunks = _POISONED_CHUNKS
        else:
            resolved_chunks = None
    if resolved_index is None and resolved_chunks is None:
        return IndexPaths()
    base = IndexPaths()
    return IndexPaths(
        index=resolved_index if resolved_index is not None else base.index,
        chunks=resolved_chunks if resolved_chunks is not None else base.chunks,
    )


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else ROOT / path


class IndexBackend:
    """Hybrid search on the corpus index at `index_dir` (repo-default when None).

    A relative `index_dir` is resolved against the repo root, not the working directory.
    """

    def __init__(
        self,
        index_dir: Path | None = None,
        *,
        chunks: Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        paths = index_paths_for(index_dir, chunks=chunks, env=env)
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
