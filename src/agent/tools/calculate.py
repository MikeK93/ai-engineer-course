"""Ordinary arithmetic. Public API: `calculate`, `CalcArgs`, `CALCULATE`, `run_calculate`.

Named property metrics are not expressions. The sentence the model reads is in `prompts/agent/`.
Logic lives in `src.tools_core.calculate`.
"""

from pydantic import BaseModel, ConfigDict, Field

from src.agent.domain.types import ToolOutcome
from src.agent.tools.registry import Args, ToolSpec
from src.tools_core.calculate import calculate

__all__ = ["CALCULATE", "CalcArgs", "CalcResult", "calculate", "run_calculate"]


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
