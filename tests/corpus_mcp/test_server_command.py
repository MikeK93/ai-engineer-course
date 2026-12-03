"""`python main.py mcp-server`: a thin dispatcher to the corpus server. Real entry, real subprocess."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _empty_built_index(path):
    """A Qdrant folder that was initialised and holds nothing: enough for the server to start."""
    from qdrant_client import QdrantClient

    QdrantClient(path=str(path)).close()
    return path


def test_mcp_server_command_starts_the_server_and_keeps_stdout_clean(tmp_path):
    """An initialised, empty index stands in for the real index; stdin is closed, so the server must exit on its own."""
    env = {**os.environ, "PYTHONPATH": str(ROOT), "CORPUS_INDEX_DIR": str(_empty_built_index(tmp_path / "idx"))}
    done = subprocess.run(
        [sys.executable, "main.py", "mcp-server"],
        input="",
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=90,
    )
    assert done.stdout == ""
    assert "corpus-mcp: starting" in done.stderr
    assert "ready, waiting for JSON-RPC" in done.stderr
    assert done.returncode == 0


def test_make_rag_all_and_run_targets():
    """`rag-all` keeps the RAG pipeline; `run` is the agent (Phase 8)."""
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "rag-all:\n\t$(PYTHON) main.py rag-all\n" in text.replace("\r\n", "\n")
    assert "run:\n\t$(PYTHON) main.py agent" in text.replace("\r\n", "\n")
