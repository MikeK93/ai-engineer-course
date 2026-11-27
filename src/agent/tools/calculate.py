"""Ordinary arithmetic. Public API: `calculate`, `CalcArgs`, `CALCULATE`, `run_calculate`.

Named property metrics are not expressions. The sentence the model reads is in `prompts/agent/`.
"""

import ast
import operator

from pydantic import BaseModel, ConfigDict, Field

from src.agent.domain.types import ToolOutcome
from src.agent.tools.registry import Args, ToolSpec

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_FUNCS = {"min": min, "max": max, "round": round, "abs": abs}


class CalcArgs(Args):
    expression: str = Field(min_length=1, max_length=200)


class CalcResult(BaseModel):
    """Success shape for one arithmetic result. An error is not this model."""

    model_config = ConfigDict(extra="forbid")

    expression: str
    result: float


CALCULATE = ToolSpec(
    name="calculate",
    args_model=CalcArgs,
    tool_result=CalcResult,
    safe=True,
    side_effect=False,
)


def calculate(expression: str) -> int | float:
    """Evaluate one arithmetic expression. Anything outside the whitelist raises ValueError."""
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("not allowed in an expression") from exc
    return _eval(tree)


def run_calculate(args: dict) -> ToolOutcome:
    """Evaluate `expression` and return plain-text success or `ERROR:` text."""
    try:
        value = calculate(str(args["expression"]))
    except ValueError as exc:
        return ToolOutcome(text=f"ERROR: {exc}", status="error")
    return ToolOutcome(text=_plain(value), status="ok")


def _plain(value: int | float) -> str:
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)


def _eval(node: ast.AST) -> int | float:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left = _eval(node.left)
        right = _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 10:
            raise ValueError("exponent is too large")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCS
        and not node.keywords
    ):
        return _FUNCS[node.func.id](*[_eval(arg) for arg in node.args])
    raise ValueError(f"not allowed in an expression: {ast.unparse(node)!r}")
