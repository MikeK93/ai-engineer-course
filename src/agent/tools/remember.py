"""Session preference memory. Public API: `RememberArgs`, `REMEMBER`, `run_remember`.

The handler is bound in the composition root over a `Memory.remember` callable.
Validation errors become `ToolOutcome` ERROR text. Descriptions live in `prompts/agent/`.
"""

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.agent.domain.types import ToolOutcome
from src.agent.tools.registry import Args, ToolSpec

__all__ = ["REMEMBER", "RememberArgs", "RememberResult", "run_remember"]


class RememberArgs(Args):
    key: Literal["focus_property", "currency_unit", "answer_style"]
    value: str = Field(min_length=1, max_length=80)


class RememberResult(BaseModel):
    """Success shape for a stored fact. An error is not this model."""

    model_config = ConfigDict(extra="forbid")

    key: str
    value: str


REMEMBER = ToolSpec(
    name="remember",
    args_model=RememberArgs,
    tool_result=RememberResult,
    safe=True,
    side_effect=False,
)


def run_remember(remember: Callable[[str, str], str], args: dict) -> ToolOutcome:
    """Persist one fact through a bound `remember(key, value)` callable."""
    try:
        text = remember(str(args["key"]), str(args["value"]))
    except ValueError as exc:
        return ToolOutcome(text=f"ERROR: {exc}", status="error")
    return ToolOutcome(text=text, status="ok")
