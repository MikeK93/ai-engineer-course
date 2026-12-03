"""`src/contracts` is shared by the agent and the MCP server: stdlib and pydantic only."""

import ast
import sys
from pathlib import Path

CONTRACTS = Path(__file__).resolve().parents[2] / "src" / "contracts"
ALLOWED = set(sys.stdlib_module_names) | {"pydantic"}


def _outside(source: str) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
    return [n for n in names if n.split(".", 1)[0] not in ALLOWED]


def test_the_checker_flags_a_non_pydantic_import():
    assert _outside("import json\nfrom pydantic import BaseModel\n") == []
    assert _outside("from src.agent.domain import types\nimport litellm\n") == ["src.agent.domain", "litellm"]


def test_contracts_import_only_stdlib_and_pydantic():
    files = sorted(CONTRACTS.glob("*.py"))
    assert files
    assert {f.name: _outside(f.read_text(encoding="utf-8")) for f in files if _outside(f.read_text(encoding="utf-8"))} == {}
