"""The corpus MCP server is its own deployable: it must not import the agent."""

import ast
from pathlib import Path

SERVER = Path(__file__).resolve().parents[2] / "src" / "corpus_mcp"


def _agent_imports(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        found += [n for n in names if n == "src.agent" or n.startswith("src.agent.")]
    return found


def test_the_checker_flags_a_bad_import():
    assert _agent_imports("from src.agent.tools.search_corpus import SearchHit\n") == [
        "src.agent.tools.search_corpus"
    ]
    assert _agent_imports("import src.agent\n") == ["src.agent"]
    assert _agent_imports("from src.rag.index import Filters\nimport json\n") == []
    assert _agent_imports("from src.contracts.search_hit import SearchHit\n") == []


def offenders(root: Path) -> dict[str, list[str]]:
    """Files under `root` (nested too) that import `src.agent`, by relative path."""
    files = sorted(root.rglob("*.py"))
    bad = {f.relative_to(root).as_posix(): _agent_imports(f.read_text(encoding="utf-8")) for f in files}
    return {k: v for k, v in bad.items() if v}


def test_a_nested_file_importing_src_agent_is_flagged(tmp_path: Path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "ok.py").write_text("import json\n", encoding="utf-8")
    (tmp_path / "tools" / "bad.py").write_text("from src.agent.core import loop\n", encoding="utf-8")
    assert offenders(tmp_path) == {"tools/bad.py": ["src.agent.core"]}


def test_corpus_mcp_never_imports_src_agent():
    assert list(SERVER.glob("*.py"))
    assert offenders(SERVER) == {}