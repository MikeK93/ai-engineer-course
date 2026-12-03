"""`src.rag` is imported only by the two index adapters. See AGENTS.md, "MCP server"."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
ALLOWED = {"agent/adapters/corpus_search.py", "corpus_mcp/index_backend.py"}


def _imports_rag(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [node.module or ""]
        if any(n == "src.rag" or n.startswith("src.rag.") for n in names):
            return True
    return False


def offenders(root: Path) -> list[str]:
    """Files under `root/agent` and `root/corpus_mcp` that import `src.rag` and are not allowed."""
    found = []
    for top in ("agent", "corpus_mcp"):
        for path in sorted((root / top).rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            if rel not in ALLOWED and _imports_rag(path.read_text(encoding="utf-8")):
                found.append(rel)
    return found


def test_src_rag_is_imported_only_by_the_two_index_adapters():
    assert offenders(SRC) == []


def test_the_scan_flags_a_bad_import(tmp_path: Path):
    for rel, source in {
        "agent/tools/bad.py": "from src.rag.index import Filters\n",
        "corpus_mcp/server.py": "import src.rag\n",
        "agent/adapters/corpus_search.py": "from src.rag.index import Filters\n",
        "corpus_mcp/index_backend.py": "from src.rag.index import Filters\n",
        "agent/core/fine.py": "import json\n",
    }.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    assert offenders(tmp_path) == ["agent/tools/bad.py", "corpus_mcp/server.py"]
