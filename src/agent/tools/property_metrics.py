"""Named commercial-real-estate metrics. Public API: `property_metrics`, `PropertyMetricsError`, `PROPERTY_METRICS`, `run_metrics`.

`calculate` stays ordinary arithmetic. The sentence the model reads is in `prompts/agent/`.
Logic lives in `src.tools_core.property_metrics`.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from src.agent.domain.types import ToolOutcome
from src.agent.tools.registry import Args, ToolSpec
from src.tools_core.property_metrics import (
    PropertyMetricsError,
    PropertyMetricsResult,
    property_metrics,
)

__all__ = [
    "PROPERTY_METRICS",
    "PropertyMetricsArgs",
    "PropertyMetricsError",
    "PropertyMetricsResult",
    "property_metrics",
    "run_metrics",
]


class PropertyMetricsArgs(Args):
    operation: Literal["noi", "cap_rate", "cash_on_cash", "equity_multiple", "irr"]
    income: float | None = None
    operating_expenses: float | None = None
    noi: float | None = None
    price: float | None = None
    annual_pre_tax_cash_flow: float | None = None
    equity_invested: float | None = None
    total_distributions: float | None = None
    cash_flows: list[float] | None = None
    period: Literal["annual", "monthly"] | None = None


PROPERTY_METRICS = ToolSpec(
    name="property_metrics",
    args_model=PropertyMetricsArgs,
    tool_result=PropertyMetricsResult,
    safe=True,
    side_effect=False,
)


def run_metrics(args: dict) -> ToolOutcome:
    """Run one metric and return plain text, with the IRR period suffix when present."""
    result = property_metrics(args)
    if isinstance(result, PropertyMetricsError):
        return ToolOutcome(text=f"ERROR: {result.code}: {result.message}", status="error")
    text = _plain(result.value)
    if result.period:
        text = f"{text} per {result.period} period"
    return ToolOutcome(text=text, status="ok")


def _plain(value: int | float) -> str:
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)
