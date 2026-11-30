"""P5.19a: role and confirmation rules live in pure policy (no mcp)."""

import ast
from pathlib import Path

import pytest

from src.corpus_mcp.policy import (
    DENIED,
    Denied,
    authorize,
    needs_confirmation,
    visible_tools,
)

POLICY = Path(__file__).resolve().parents[2] / "src" / "corpus_mcp" / "policy.py"

_CASES = [
    # role, tool, visible, authorized, needs_confirm
    ("reader", "search_corpus", True, True, False),
    ("reader", "calculate", True, True, False),
    ("reader", "property_metrics", True, True, False),
    ("reader", "request_more_details", False, False, True),
    ("reader", "submit_offer", False, False, True),
    ("writer", "search_corpus", True, True, False),
    ("writer", "calculate", True, True, False),
    ("writer", "property_metrics", True, True, False),
    ("writer", "request_more_details", True, True, True),
    ("writer", "submit_offer", True, True, True),
]


@pytest.mark.parametrize("role,tool,visible,ok,confirm", _CASES)
def test_role_tool_table(role, tool, visible, ok, confirm):
    assert (tool in visible_tools(role)) is visible
    assert needs_confirmation(tool) is confirm
    if ok:
        authorize(role, tool)
    else:
        with pytest.raises(Denied) as exc:
            authorize(role, tool)
        assert str(exc.value) == DENIED


def test_unknown_role_and_unknown_tool_same_denied_text():
    with pytest.raises(Denied) as a:
        authorize("nope", "search_corpus")
    with pytest.raises(Denied) as b:
        authorize("writer", "not_a_tool")
    assert str(a.value) == str(b.value) == DENIED


def test_policy_imports_no_mcp():
    source = POLICY.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("mcp")
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("mcp")
