"""Ordinary arithmetic. A call outside the helper whitelist is rejected."""

import json
from pathlib import Path

import pytest

from src.agent.tools.calculate import CALCULATE, calculate
from src.agent.tools.registry import build_specs, load_descriptions

ROOT = Path(__file__).resolve().parents[2]


def test_min_and_addition():
    assert calculate("min(95, 80) + 12.5") == 92.5


def test_import_is_rejected():
    with pytest.raises(ValueError):
        calculate("__import__('os')")


def test_attribute_access_is_rejected():
    with pytest.raises(ValueError):
        calculate("(1).real")


def test_unknown_function_is_rejected():
    for expression in (
        "irr([-100, 60, 60])",
        "cap_rate(52090, 1189900)",
        "sqrt(4)",
    ):
        with pytest.raises(ValueError) as raised:
            calculate(expression)
        assert str(raised.value) == f"not allowed in an expression: {expression!r}"


def test_exponent_cap():
    assert calculate("2 ** 10") == 1024
    with pytest.raises(ValueError):
        calculate("2 ** 11")


def test_spec_is_safe_and_the_description_comes_from_the_file():
    assert CALCULATE.name == "calculate"
    assert CALCULATE.safe is True
    assert CALCULATE.side_effect is False
    source = (ROOT / "src" / "agent" / "tools" / "calculate.py").read_text(encoding="utf-8")
    description = load_descriptions("v1")["calculate"]["description"]
    assert description not in source
    specs = build_specs([CALCULATE], load_descriptions("v1"))
    function = specs[0]["function"]
    assert function["description"] == description
    assert function["parameters"]["additionalProperties"] is False
    assert function["parameters"]["properties"]["expression"]["description"] == "expression"
    assert "title" not in json.dumps(specs)
