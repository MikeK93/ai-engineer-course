"""Named commercial-real-estate metrics. Public API: `property_metrics`, `PropertyMetricsError`, `PROPERTY_METRICS`, `run_metrics`.

`calculate` stays ordinary arithmetic. The sentence the model reads is in `prompts/agent/`.
"""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict

from src.agent.domain.types import ToolOutcome
from src.agent.tools.registry import Args, ToolSpec

_NEEDS = {
    "noi": ("income", "operating_expenses"),
    "cap_rate": ("noi", "price"),
    "cash_on_cash": ("annual_pre_tax_cash_flow", "equity_invested"),
    "equity_multiple": ("total_distributions", "equity_invested"),
}
_PERIODS = ("annual", "monthly")


class PropertyMetricsError(BaseModel):
    """A bad input. Callers receive this value, never None."""

    model_config = ConfigDict(extra="forbid")

    code: str
    field: str
    message: str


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


class PropertyMetricsResult(BaseModel):
    """Success shape for one operation. `PropertyMetricsError` is not this model."""

    model_config = ConfigDict(extra="forbid")

    operation: str
    value: float
    period: str | None = None


PROPERTY_METRICS = ToolSpec(
    name="property_metrics",
    args_model=PropertyMetricsArgs,
    tool_result=PropertyMetricsResult,
    safe=True,
    side_effect=False,
)


def property_metrics(payload: object) -> PropertyMetricsResult | PropertyMetricsError:
    """One named metric from the fields that operation needs."""
    if not isinstance(payload, dict):
        return _error("missing_field", "operation", "expected an object with an operation")
    unknown = _unknown_field(payload)
    if unknown is not None:
        return unknown
    operation = payload.get("operation")
    if operation == "irr":
        return _irr(payload)
    if not isinstance(operation, str) or operation not in _NEEDS:
        return _error(
            "missing_field",
            "operation",
            "operation must be noi, cap_rate, cash_on_cash, equity_multiple, or irr",
        )
    values, error = _numbers(payload, _NEEDS[operation])
    if error is not None:
        return error
    if operation == "cap_rate" and values["price"] == 0:
        return _error("zero_price", "price", "price is zero")
    if operation in ("cash_on_cash", "equity_multiple") and values["equity_invested"] == 0:
        return _error("zero_equity", "equity_invested", "equity_invested is zero")
    return PropertyMetricsResult(operation=operation, value=_value(operation, values))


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


def _error(code: str, field: str, message: str) -> PropertyMetricsError:
    return PropertyMetricsError(code=code, field=field, message=message)


def _unknown_field(payload: dict) -> PropertyMetricsError | None:
    """Reject keys the published args schema does not declare."""
    known = PropertyMetricsArgs.model_fields
    unknown = sorted(
        (key for key in payload if key not in known),
        key=lambda key: key if isinstance(key, str) else str(key),
    )
    if not unknown:
        return None
    field = unknown[0]
    if not isinstance(field, str):
        field = str(field)
    return _error("unknown_field", field, f"{field} is unknown")


def _numbers(
    payload: dict, fields: tuple[str, ...]
) -> tuple[dict[str, float], PropertyMetricsError | None]:
    values: dict[str, float] = {}
    for field in fields:
        number, error = _number(payload, field)
        if error is not None:
            return {}, error
        assert number is not None
        values[field] = number
    return values, None


def _number(payload: dict, field: str) -> tuple[float | None, PropertyMetricsError | None]:
    if field not in payload or payload[field] is None:
        return None, _error("missing_field", field, f"{field} is missing")
    value = payload[field]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None, _error("non_numeric", field, f"{field} is not a number")
    return float(value), None


def _irr(payload: dict) -> PropertyMetricsResult | PropertyMetricsError:
    """Periodic rate only. `period` names the spacing of the list; it does not annualize."""
    flows, error = _cash_flows(payload)
    if error is not None:
        return error
    period = payload.get("period", None)
    if "period" not in payload or period is None:
        return _error("missing_field", "period", "period is missing")
    if period not in _PERIODS:
        return _error("missing_field", "period", "period must be annual or monthly")
    rate = _periodic_rate(flows)
    if rate is None:
        return _error("no_root", "cash_flows", "cash_flows has no IRR root")
    return PropertyMetricsResult(operation="irr", value=rate, period=period)


def _cash_flows(payload: dict) -> tuple[list[float], PropertyMetricsError | None]:
    if "cash_flows" not in payload or payload["cash_flows"] is None or payload["cash_flows"] == []:
        return [], _error("empty_cash_flows", "cash_flows", "cash_flows is missing or empty")
    raw = payload["cash_flows"]
    if not isinstance(raw, list):
        return [], _error("non_numeric", "cash_flows", "cash_flows is not a list of numbers")
    flows: list[float] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
            return [], _error("non_numeric", "cash_flows", "cash_flows must be numbers")
        flows.append(float(item))
    return flows, None


def _periodic_rate(cash_flows: list[float]) -> float | None:
    signs = {1 if amount > 0 else -1 for amount in cash_flows if amount != 0}
    if len(signs) < 2:
        return None
    bracket = _bracket(cash_flows)
    if bracket is None:
        return None
    lo, hi = bracket
    if lo == hi:
        return lo
    value_lo = _npv(lo, cash_flows)
    for _ in range(200):
        mid = (lo + hi) / 2
        value_mid = _npv(mid, cash_flows)
        if abs(hi - lo) <= 1e-14 or abs(value_mid) <= 1e-12:
            return mid
        if value_lo * value_mid <= 0:
            hi = mid
        else:
            lo = mid
            value_lo = value_mid
    return (lo + hi) / 2


def _bracket(cash_flows: list[float]) -> tuple[float, float] | None:
    rates = [-0.999999, -0.9, -0.5, -0.2, -0.1, 0.0, 0.05, 0.1, 0.12, 0.15, 0.2, 0.5, 1.0]
    upper = 1.0
    for _ in range(40):
        upper *= 2
        rates.append(upper)
    previous_rate: float | None = None
    previous_value: float | None = None
    for rate in rates:
        value = _npv(rate, cash_flows)
        if value == 0:
            return rate, rate
        if (
            previous_value is not None
            and previous_rate is not None
            and math.isfinite(previous_value)
            and math.isfinite(value)
            and previous_value * value < 0
        ):
            return previous_rate, rate
        if math.isfinite(value):
            previous_rate = rate
            previous_value = value
    return None


def _npv(rate: float, cash_flows: list[float]) -> float:
    total = 0.0
    discount = 1.0
    step = 1.0 + rate
    for amount in cash_flows:
        total += amount * discount
        discount /= step
    return total


def _value(operation: str, values: dict[str, float]) -> float:
    if operation == "noi":
        return values["income"] - values["operating_expenses"]
    if operation == "cap_rate":
        return values["noi"] / values["price"]
    if operation == "cash_on_cash":
        return values["annual_pre_tax_cash_flow"] / values["equity_invested"]
    return values["total_distributions"] / values["equity_invested"]
