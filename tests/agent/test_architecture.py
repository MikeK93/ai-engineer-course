"""AST import scan for the src/agent dependency rule. See AGENTS.md."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
AGENT = REPO / "src" / "agent"
EVAL = REPO / "src" / "agent_eval"
LAYERS = ("domain", "core", "tools", "adapters", "app")
STDLIB = set(sys.stdlib_module_names) | {"__future__"}

# Inner layers (domain, core, tools) may not import these. Adapters may.
# The allowlist below is what the scan enforces; these names are the review list.
BANNED_IN_INNER = ("litellm", "mcp", "qdrant_client", "src.rag")


def _package(path: Path, repo: Path) -> str:
    rel = path.relative_to(repo)
    if path.name == "__init__.py":
        return ".".join(rel.parent.parts)
    return ".".join(rel.with_suffix("").parts[:-1])


def _layer(rel: Path) -> str | None:
    if rel.suffix != ".py":
        return None
    if len(rel.parts) == 1:
        return "root"
    if rel.parts[0] in LAYERS:
        return rel.parts[0]
    return None


def _resolve(package: str, node: ast.ImportFrom) -> str:
    if node.level == 0:
        return node.module or ""
    parts = package.split(".") if package else []
    drop = node.level - 1
    if drop > len(parts):
        return "<bad-relative>"
    base = parts[: len(parts) - drop]
    if node.module:
        base.extend(node.module.split("."))
    return ".".join(base)


def _imports(source: str, package: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.extend((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.append((node.lineno, _resolve(package, node)))
    return found


def _under(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(prefix + ".")


def _allowed(layer: str, module: str) -> bool:
    top = module.split(".", 1)[0]
    if top in STDLIB:
        return True
    if layer == "root":
        return False
    if top == "pydantic" or _under(module, "src.contracts") or _under(module, "src.tools_core"):
        return True
    if layer == "domain":
        return _under(module, "src.agent.domain")
    if layer == "core":
        return _under(module, "src.agent.domain") or _under(module, "src.agent.core")
    if layer == "tools":
        return _under(module, "src.agent.domain") or _under(module, "src.agent.tools")
    if layer == "adapters":
        return not (_under(module, "src.agent.app") or _under(module, "src.agent_eval"))
    return layer == "app"


def violations(agent_root: Path, repo: Path) -> list[str]:
    """Import lines that break the dependency rule, as 'path:line: layer imports module'."""
    found: list[str] = []
    for path in sorted(agent_root.rglob("*.py")):
        layer = _layer(path.relative_to(agent_root))
        if layer is None:
            continue
        for line, module in _imports(path.read_text(encoding="utf-8"), _package(path, repo)):
            if module and not _allowed(layer, module):
                rel = path.relative_to(repo).as_posix()
                found.append(f"{rel}:{line}: {layer} imports {module}")
    return found


def test_src_agent_obeys_the_dependency_rule():
    assert violations(AGENT, REPO) == []


def test_scanner_detects_a_forbidden_import(tmp_path: Path):
    agent = tmp_path / "src" / "agent"

    def write(rel: str, source: str) -> None:
        path = agent / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    write("domain/ok.py", "import pydantic\nfrom src.agent.domain.types import Message\n")
    write(
        "domain/leak.py",
        "import litellm\nimport mcp\nimport qdrant_client\nfrom src.rag.retrieve import Retriever\n",
    )
    write("core/tools_leak.py", "from src.agent.tools.calculate import calculate\n")
    write("tools/core_leak.py", "from src.agent.core.loop import AgentLoop\n")
    write("adapters/edge.py", "import mcp\nfrom src.rag.retrieve import Retriever\n")
    write("adapters/up.py", "from ..app.cli import main\n")

    text = "\n".join(violations(agent, tmp_path))
    assert "domain/ok.py" not in text
    assert "adapters/edge.py" not in text
    for name in (*BANNED_IN_INNER, "src.agent.tools", "src.agent.core", "src.agent.app"):
        assert name in text, name
    assert "domain/leak.py" in text
    assert "adapters/up.py" in text


def eval_violations(eval_root: Path, repo: Path) -> list[str]:
    """Import lines under src/agent_eval that reach adapters or the edge stack."""
    found: list[str] = []
    for path in sorted(eval_root.rglob("*.py")):
        for line, module in _imports(path.read_text(encoding="utf-8"), _package(path, repo)):
            if module and not _eval_allowed(module):
                rel = path.relative_to(repo).as_posix()
                found.append(f"{rel}:{line}: agent_eval imports {module}")
    return found


def _eval_allowed(module: str) -> bool:
    top = module.split(".", 1)[0]
    if top in STDLIB or top == "pydantic":
        return True
    return (
        _under(module, "src.agent.domain")
        or _under(module, "src.agent.core")
        or _under(module, "src.agent_eval")
    )


def test_agent_eval_does_not_import_adapters():
    assert eval_violations(EVAL, REPO) == []


def test_eval_scanner_detects_an_adapter_import(tmp_path: Path):
    root = tmp_path / "src" / "agent_eval"
    root.mkdir(parents=True)
    (root / "ok.py").write_text("from src.agent.domain.trace import Trace\n", encoding="utf-8")
    (root / "leak.py").write_text(
        "from src.agent.adapters.mcp_client import Client\nimport litellm\n",
        encoding="utf-8",
    )
    text = "\n".join(eval_violations(root, tmp_path))
    assert "ok.py" not in text
    assert "src.agent.adapters" in text
    assert "litellm" in text
