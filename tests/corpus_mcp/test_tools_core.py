"""`src/tools_core` stays stdlib and pydantic only (no agent, no litellm)."""

import ast
from pathlib import Path

TOOLS_CORE = Path(__file__).resolve().parents[2] / "src" / "tools_core"

_FORBIDDEN_PREFIXES = ("src.agent", "litellm")


def _forbidden_imports(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for name in names:
            if any(name == p or name.startswith(p + ".") for p in _FORBIDDEN_PREFIXES):
                found.append(name)
    return found


def offenders(root: Path) -> dict[str, list[str]]:
    """Files under `root` that import `src.agent` or `litellm`, by relative path."""
    files = sorted(root.rglob("*.py"))
    bad = {
        f.relative_to(root).as_posix(): _forbidden_imports(f.read_text(encoding="utf-8"))
        for f in files
    }
    return {k: v for k, v in bad.items() if v}


def test_the_checker_flags_src_agent_and_litellm():
    assert _forbidden_imports("from src.agent.tools.ticket import request_more_details\n") == [
        "src.agent.tools.ticket"
    ]
    assert _forbidden_imports("import litellm\n") == ["litellm"]
    assert _forbidden_imports("from litellm import completion\n") == ["litellm"]
    assert _forbidden_imports("import json\nfrom pydantic import BaseModel\n") == []


def test_a_fixture_module_under_tools_core_is_flagged(tmp_path: Path):
    (tmp_path / "nested").mkdir()
    (tmp_path / "ok.py").write_text("import json\n", encoding="utf-8")
    (tmp_path / "nested" / "bad.py").write_text("import litellm\n", encoding="utf-8")
    assert offenders(tmp_path) == {"nested/bad.py": ["litellm"]}


def test_tools_core_never_imports_agent_or_litellm():
    assert list(TOOLS_CORE.glob("*.py"))
    assert offenders(TOOLS_CORE) == {}
