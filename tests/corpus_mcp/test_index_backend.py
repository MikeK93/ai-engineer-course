"""The server's index backend fails with a clear message instead of a traceback or a silent empty index."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from qdrant_client import QdrantClient

from src.corpus_mcp.index_backend import IndexBackend, IndexUnavailable
from src.rag.config import IndexPaths

ROOT = Path(__file__).resolve().parents[2]


def test_a_missing_index_names_the_path_and_the_build_command(tmp_path):
    missing = tmp_path / "nope"
    with pytest.raises(IndexUnavailable) as err:
        IndexBackend(missing)
    assert str(missing) in str(err.value) and "main.py index" in str(err.value)
    assert not missing.exists(), "a missing index must not be created empty"


def test_an_empty_index_folder_is_reported_as_not_built(tmp_path):
    with pytest.raises(IndexUnavailable, match="main.py index"):
        IndexBackend(tmp_path)


def test_an_index_held_by_another_process_is_reported_as_locked(tmp_path):
    holder = QdrantClient(path=str(tmp_path))
    try:
        with pytest.raises(IndexUnavailable) as err:
            IndexBackend(tmp_path)
    finally:
        holder.close()
    assert "locked" in str(err.value) and str(tmp_path) in str(err.value)


def test_the_default_index_is_under_the_repo_not_the_working_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert IndexPaths().index == ROOT / "index"


def test_index_hw03_pairs_with_poisoned_chunks_by_default():
    from src.corpus_mcp.index_backend import index_paths_for

    paths = index_paths_for(ROOT / "index_hw03")
    assert paths.index == ROOT / "index_hw03"
    assert paths.chunks == ROOT / "data" / "poisoned" / "chunks.jsonl"


def test_explicit_chunks_override_the_poisoned_default(tmp_path):
    from src.corpus_mcp.index_backend import index_paths_for

    custom = tmp_path / "chunks.jsonl"
    paths = index_paths_for(ROOT / "index_hw03", chunks=custom)
    assert paths.chunks == custom


def test_hw02_index_keeps_default_chunks():
    from src.corpus_mcp.index_backend import index_paths_for

    paths = index_paths_for(ROOT / "index")
    assert paths.chunks == IndexPaths().chunks


def test_corpus_chunks_env_overrides_poisoned_default(tmp_path):
    from src.corpus_mcp.index_backend import index_paths_for

    custom = tmp_path / "alt.jsonl"
    paths = index_paths_for(ROOT / "index_hw03", env={"CORPUS_CHUNKS": str(custom)})
    assert paths.chunks == custom



def test_a_relative_index_dir_is_resolved_against_the_repo(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(IndexUnavailable) as err:
        IndexBackend(Path("no-such-index-dir"))
    assert str(ROOT / "no-such-index-dir") in str(err.value)


def test_fake_retriever_populates_search_and_rerank_ms():
    class _Reranker:
        def __init__(self) -> None:
            self.calls = 0

        def rerank(self, query, hits, top=5):
            self.calls += 1
            return hits

    class _Retriever:
        def __init__(self) -> None:
            self.config = None
            self.reranker = _Reranker()

        def search(self, query, config="hybrid", *, filters=None, k=5):
            self.config = config
            hit = type("Hit", (), {"chunk": {
                "chunk_id": "c1",
                "source": "om.pdf",
                "section": "",
                "as_of": "",
                "text": "Rent",
            }})()
            if config == "rerank":
                return self.reranker.rerank(query, [hit], top=k)
            return [hit]

    class _Backend(IndexBackend):
        def __init__(self, retriever) -> None:
            self._retriever = retriever

    raw = _Retriever()
    backend = _Backend(raw)
    hits = backend.search("rent", 2, doc_types=("om",), as_of_min=None)
    assert raw.config == "rerank"
    assert raw.reranker.calls == 1
    assert hits[0].chunk_id == "c1"
    assert backend.search_ms >= 0
    assert backend.rerank_ms >= 0


def test_the_real_entry_exits_with_the_message_and_clean_stdout_when_the_index_is_missing(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(ROOT), "CORPUS_INDEX_DIR": str(tmp_path / "gone")}
    done = subprocess.run(
        [sys.executable, "-m", "src.corpus_mcp.server"],
        input="",
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=60,
    )
    assert done.returncode == 1
    assert done.stdout == ""
    assert "index not found" in done.stderr and "Traceback" not in done.stderr
