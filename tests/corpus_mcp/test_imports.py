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


def test_corpus_mcp_never_imports_src_agent():
    files = sorted(SERVER.glob("*.py"))
    assert files
    bad = {f.name: _agent_imports(f.read_text(encoding="utf-8")) for f in files}
    assert {k: v for k, v in bad.items() if v} == {}
