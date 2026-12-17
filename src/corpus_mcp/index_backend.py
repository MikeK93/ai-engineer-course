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
import time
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
        self._paths = paths

    def search(
        self, query: str, k: int, *, doc_types: tuple[str, ...] | None, as_of_min: str | None
    ) -> list[SearchHit]:
        paths = getattr(self, "_paths", None)
        if paths is not None:
            _adopt_new_chunks(self._retriever, paths)
        found, self.search_ms, self.rerank_ms = _timed_rerank(
            self._retriever,
            query,
            filters=Filters(doc_types=doc_types, as_of_min=as_of_min),
            k=k,
        )
        return [_hit(hit.chunk) for hit in found]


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


class OcrRequired(Exception):
    """A PDF has no text layer. `pages` are the 1-based numbers `extract_pdf` flagged."""

    def __init__(self, pages: list[int]):
        self.pages = list(pages)
        super().__init__("ocr required")


def ingest_file(
    path: Path,
    *,
    doc_id: str,
    title: str,
    env: Mapping[str, str],
    version_of: str | None = None,
) -> tuple[int, str | None, str]:
    """Extract, normalize, chunk, and upsert one PDF or HTML file into the corpus index.

    Returns `(0, doc_id, text)` when the normalized text hash is already stored:
    nothing is written, and `doc_id` is the document that already holds `text`.
    Otherwise returns `(n, None, text)` with `n` the number of new chunks.
    `version_of` is the document id this body revises. A PDF whose pages are only
    `ocr_required` raises `OcrRequired` and is not indexed.
    Chunks are appended to the chunks file `index_paths_for` pairs with `env`
    (`CORPUS_INDEX_DIR` / `CORPUS_CHUNKS`). Vectors go into that same Qdrant folder.
    shortcut: an in-process retriever is updated in place; a second client cannot
    open the folder. When another process holds the lock, the chunks file is kept
    and that process upserts them on its next search.
    """
    from src.rag.extract import extract_html, extract_pdf
    from src.rag.models import OCR_REQUIRED, OK

    extract = extract_pdf if path.suffix.lower() == ".pdf" else extract_html
    pages = extract(path)
    if path.suffix.lower() == ".pdf":
        needed = [page.number for page in pages if page.status == OCR_REQUIRED]
        if needed and not any(page.status == OK and page.text.strip() for page in pages):
            raise OcrRequired(needed)
    return _index_pages(path, pages, doc_id=doc_id, title=title, env=env, version_of=version_of)


def ocr_and_index(
    path: Path,
    *,
    doc_id: str,
    title: str,
    env: Mapping[str, str],
    version_of: str | None = None,
) -> tuple[int, str | None, str]:
    """OCR one uploaded PDF with `run_ocr`, then normalize, chunk, and upsert it.

    `run_ocr` is the function `python main.py ocr` calls. This does not OCR a file
    that still has a text layer, and it does not rebuild the rest of the corpus.
    The return is the same tuple as `ingest_file`.
    """
    import json
    import shutil
    from datetime import datetime, timezone

    import yaml

    from src.rag.config import IngestPaths
    from src.rag.extract import extract_pdf
    from src.rag.ingest import _merge_ocr
    from src.rag.meta import load_catalog
    from src.rag.models import OCR_REQUIRED, OK
    from src.rag.ocr import run_ocr
    from src.rag.store import load_ocr_pages

    pages = extract_pdf(path)
    needed = [page.number for page in pages if page.status == OCR_REQUIRED]
    if not needed:
        raise ValueError("no extractable text")
    work = path.parent / f".ocr-{path.stem}"
    pdfs = work / "pdfs"
    pdfs.mkdir(parents=True, exist_ok=True)
    linked = pdfs / path.name
    if not linked.exists():
        try:
            os.link(path, linked)
        except OSError:
            shutil.copyfile(path, linked)
    rel = f"pdfs/{path.name}"
    meta = work / "doc_meta.yaml"
    meta.write_text(
        yaml.safe_dump(
            [{
                "file": rel,
                "title": title or path.stem,
                "doc_type": "listing",
                "as_of": datetime.now(timezone.utc).date().isoformat(),
            }],
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    manifest = work / "manifest.json"
    manifest.write_text(
        json.dumps({"files": {rel: {"ocr_required_pages": needed}}}),
        encoding="utf-8",
    )
    paths = IngestPaths(
        data=work,
        doc_meta=meta,
        ocr=work / "ocr",
        manifest=manifest,
        md=work / "md",
        manifest_dir=work / "manifests",
        audit_dir=work / "audit",
        cache=work / "cache",
    )
    try:
        run_ocr(paths=paths, log=lambda _message: None)
    except SystemExit as exc:
        raise RuntimeError(str(exc)) from exc
    merged = _merge_ocr(pages, load_ocr_pages(paths.ocr, load_catalog(meta, work)[0].doc_id))
    if not any(page.status == OK and page.text.strip() for page in merged):
        raise ValueError("ocr found no text")
    return _index_pages(path, merged, doc_id=doc_id, title=title, env=env, version_of=version_of)


def _index_pages(
    path: Path,
    pages: list,
    *,
    doc_id: str,
    title: str,
    env: Mapping[str, str],
    version_of: str | None = None,
) -> tuple[int, str | None, str]:
    from dataclasses import asdict
    from datetime import datetime, timezone

    from src.corpus_mcp.config import Config
    from src.rag.chunk import chunk_document
    from src.rag.dedup import content_hash
    from src.rag.embed import Embedder
    from src.rag.index import open_client, upsert_chunks
    from src.rag.models import OK
    from src.rag.normalize import normalize_pages
    from src.rag.retrieve import live_retriever
    from src.rag.store import read_markdown, write_markdown
    from src.rag.tokens import count_tokens

    pages = normalize_pages(pages)
    readable = [page for page in pages if page.status == OK and page.text.strip()]
    if not readable:
        raise ValueError("no extractable text")
    text = "\n\n".join(page.text for page in readable)
    digest = content_hash(text)
    paths = index_paths_for(Config.from_env(env).index_dir, env=env)
    previous = _read_chunks(paths.chunks)
    held = next((row for row in previous if row.get("doc_hash") == digest), None)
    if held is not None:
        return 0, str(held.get("doc_id") or ""), text
    front = {
        "doc_id": doc_id,
        "title": title or doc_id,
        "source": f"uploads/{path.name}",
        "doc_type": "listing",
        "as_of": datetime.now(timezone.utc).date().isoformat(),
        "content_hash": digest,
        "ocr_pages": [
            page.number for page in pages if page.source == "ocr" and page.status == OK
        ],
    }
    if version_of:
        front["version_of"] = version_of
    markdown = path.with_suffix(".md")
    write_markdown(markdown, front, pages)
    try:
        stored, body = read_markdown(markdown)
        fresh = [asdict(chunk) for chunk in chunk_document(stored, body, count_tokens)]
    finally:
        markdown.unlink(missing_ok=True)
    if not fresh:
        raise ValueError("no extractable text")
    merged = [row for row in previous if row.get("doc_id") != doc_id] + fresh
    _write_chunks(paths.chunks, merged)
    live = live_retriever(paths.index)
    opened = None
    try:
        client = live.client if live is not None else None
        if client is None:
            opened = open_client(paths.index)
            client = opened
        embedder = (
            live.embedder if live is not None
            else Embedder(cache=paths.embedding_cache, log=lambda _message: None)
        )
        upsert_chunks(fresh, embedder, client)
        if live is not None:
            _refresh(live, merged)
    except Exception as exc:
        if opened is None and "already accessed" in str(exc):
            return len(fresh), None, text
        _restore_chunks(paths.chunks, previous)
        raise
    finally:
        if opened is not None:
            opened.close()
    return len(fresh), None, text


def _read_chunks(path: Path) -> list[dict]:
    import json

    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_chunks(path: Path, rows: list[dict]) -> None:
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")


def _restore_chunks(path: Path, previous: list[dict]) -> None:
    if previous:
        _write_chunks(path, previous)
    elif path.is_file():
        path.unlink()


def _adopt_new_chunks(retriever, paths) -> None:
    """Upsert chunk rows written into `paths.chunks` after this retriever was opened."""
    path = paths.chunks
    if not path.is_file():
        return
    stamp = path.stat().st_mtime_ns
    if stamp == getattr(retriever, "_chunks_stamp", None):
        return
    rows = _read_chunks(path)
    known = set(retriever.chunks)
    fresh = [row for row in rows if row.get("chunk_id") not in known]
    if fresh:
        from src.rag.index import upsert_chunks

        upsert_chunks(fresh, retriever.embedder, retriever.client)
    if fresh or len(rows) != len(retriever.chunks):
        _refresh(retriever, rows)
    retriever._chunks_stamp = path.stat().st_mtime_ns


def _refresh(retriever, merged: list[dict]) -> None:
    from src.rag.bm25 import Bm25Index

    retriever.chunks = {row["chunk_id"]: row for row in merged}
    retriever.bm25 = Bm25Index(merged)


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
