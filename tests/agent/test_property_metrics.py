"""Named property metrics. A bad input is an error value, never None."""

import json
import math
from pathlib import Path

import pytest

from src.agent.tools.property_metrics import (
    PROPERTY_METRICS,
    PropertyMetricsError,
    PropertyMetricsResult,
    property_metrics,
)
from src.agent.tools.registry import build_specs, load_descriptions

ROOT = Path(__file__).resolve().parents[2]
_IRR = (-7 + math.sqrt(69)) / 10
_FLOWS = [-100, 60, 60]


def test_closed_form_pins():
    noi = property_metrics({"operation": "noi", "income": 120, "operating_expenses": 45})
    cap = property_metrics({"operation": "cap_rate", "noi": 75, "price": 1000})
    cash = property_metrics(
        {
            "operation": "cash_on_cash",
            "annual_pre_tax_cash_flow": 8,
            "equity_invested": 100,
        }
    )
    multiple = property_metrics(
        {"operation": "equity_multiple", "total_distributions": 5, "equity_invested": 2}
    )
    assert isinstance(noi, PropertyMetricsResult)
    assert noi.value == 75
    assert cap.value == 75 / 1000
    assert cap.value == pytest.approx(0.075)
    assert cash.value == 8 / 100
    assert cash.value == pytest.approx(0.08)
    assert multiple.value == 2.5


@pytest.mark.parametrize(
    ("payload", "code", "field"),
    [
        ({"income": 120, "operating_expenses": 45}, "missing_field", "operation"),
        ({"operation": "noi", "income": 120}, "missing_field", "operating_expenses"),
        (
            {"operation": "noi", "income": 120, "operating_expenses": None},
            "missing_field",
            "operating_expenses",
        ),
        ({"operation": "noi", "operating_expenses": 45}, "missing_field", "income"),
        (
            {"operation": "waterfall", "income": 120, "operating_expenses": 45},
            "missing_field",
            "operation",
        ),
        ({"operation": "cap_rate", "noi": 75}, "missing_field", "price"),
        (
            {"operation": "cash_on_cash", "equity_invested": 100},
            "missing_field",
            "annual_pre_tax_cash_flow",
        ),
        (
            {"operation": "equity_multiple", "total_distributions": 5},
            "missing_field",
            "equity_invested",
        ),
        (
            {"operation": "noi", "income": "120", "operating_expenses": 45},
            "non_numeric",
            "income",
        ),
        (
            {"operation": "noi", "income": True, "operating_expenses": 45},
            "non_numeric",
            "income",
        ),
        (
            {"operation": "noi", "income": float("nan"), "operating_expenses": 45},
            "non_numeric",
            "income",
        ),
        (
            {"operation": "cap_rate", "noi": 75, "price": "free"},
            "non_numeric",
            "price",
        ),
        ({"operation": "cap_rate", "noi": 75, "price": 0}, "zero_price", "price"),
        ({"operation": "cap_rate", "noi": 75, "price": 0.0}, "zero_price", "price"),
        (
            {
                "operation": "cash_on_cash",
                "annual_pre_tax_cash_flow": 8,
                "equity_invested": 0,
            },
            "zero_equity",
            "equity_invested",
        ),
        (
            {
                "operation": "equity_multiple",
                "total_distributions": 5,
                "equity_invested": 0,
            },
            "zero_equity",
            "equity_invested",
        ),
    ],
)
def test_bad_input_returns_an_error(payload, code, field):
    result = property_metrics(payload)
    assert result is not None
    assert isinstance(result, PropertyMetricsError)
    assert result.code == code
    assert result.field == field
    assert result.message


def test_payload_that_is_not_an_object_is_an_error():
    result = property_metrics([120, 45])
    assert result is not None
    assert isinstance(result, PropertyMetricsError)
    assert result.code == "missing_field"
    assert result.field == "operation"


def test_unknown_field_does_not_return_the_noi():
    result = property_metrics(
        {"operation": "noi", "income": 120, "operating_expenses": 45, "waterfall": 1}
    )
    assert result is not None
    assert isinstance(result, PropertyMetricsError)
    assert not isinstance(result, PropertyMetricsResult)
    assert result.code == "unknown_field"
    assert result.field == "waterfall"
    assert result.message
    assert getattr(result, "value", None) != 75


def _npv(rate: float, cash_flows: list[float]) -> float:
    return sum(amount / (1 + rate) ** period for period, amount in enumerate(cash_flows))


def test_irr_pin_names_the_period_and_is_not_annualized():
    values = []
    for period in ("annual", "monthly"):
        result = property_metrics(
            {"operation": "irr", "cash_flows": _FLOWS, "period": period}
        )
        assert result is not None
        assert isinstance(result, PropertyMetricsResult)
        assert result.operation == "irr"
        assert result.period == period
        assert result.value == pytest.approx(_IRR, abs=1e-9)
        assert _npv(result.value, _FLOWS) == pytest.approx(0, abs=1e-8)
        values.append(result.value)
    assert values[0] == pytest.approx(values[1], abs=1e-12)
    assert values[1] != pytest.approx(_IRR * 12, abs=1e-4)


@pytest.mark.parametrize(
    ("payload", "code", "field"),
    [
        ({"operation": "irr", "period": "annual"}, "empty_cash_flows", "cash_flows"),
        (
            {"operation": "irr", "cash_flows": [], "period": "monthly"},
            "empty_cash_flows",
            "cash_flows",
        ),
        (
            {"operation": "irr", "cash_flows": None, "period": "annual"},
            "empty_cash_flows",
            "cash_flows",
        ),
        (
            {"operation": "irr", "cash_flows": [-100, "60", 60], "period": "annual"},
            "non_numeric",
            "cash_flows",
        ),
        (
            {"operation": "irr", "cash_flows": _FLOWS},
            "missing_field",
            "period",
        ),
        (
            {"operation": "irr", "cash_flows": _FLOWS, "period": "weekly"},
            "missing_field",
            "period",
        ),
        (
            {"operation": "irr", "cash_flows": [10, 20, 30], "period": "annual"},
            "no_root",
            "cash_flows",
        ),
        (
            {"operation": "irr", "cash_flows": [-10, -20, -30], "period": "monthly"},
            "no_root",
            "cash_flows",
        ),
    ],
)
def test_irr_bad_input_returns_an_error(payload, code, field):
    result = property_metrics(payload)
    assert result is not None
    assert isinstance(result, PropertyMetricsError)
    assert result.code == code
    assert result.field == field


_INPUTS = (
    "operation",
    "income",
    "operating_expenses",
    "noi",
    "price",
    "annual_pre_tax_cash_flow",
    "equity_invested",
    "total_distributions",
    "cash_flows",
    "period",
)


def test_spec_is_safe_and_the_description_comes_from_the_file():
    assert PROPERTY_METRICS.name == "property_metrics"
    assert PROPERTY_METRICS.safe is True
    assert PROPERTY_METRICS.side_effect is False
    source = (ROOT / "src" / "agent" / "tools" / "property_metrics.py").read_text(encoding="utf-8")
    descriptions = load_descriptions("v1")
    description = descriptions["property_metrics"]["description"]
    assert description not in source
    assert "\n" not in description
    specs = build_specs([PROPERTY_METRICS], descriptions)
    function = specs[0]["function"]
    assert function["name"] == "property_metrics"
    assert function["description"] == description
    schema = function["parameters"]
    assert schema["additionalProperties"] is False
    assert "description" not in schema
    assert set(schema["properties"]) == set(_INPUTS)
    assert schema["required"] == ["operation"]
    params = descriptions["property_metrics"]["params"]
    for field in _INPUTS:
        assert schema["properties"][field]["description"] == params[field]
    dumped = json.dumps(schema)
    for name in ("noi", "cap_rate", "cash_on_cash", "equity_multiple", "irr"):
        assert name in dumped
    assert "annual" in dumped and "monthly" in dumped
    for banned in ("waterfall", "tax", "leverage"):
        assert banned not in schema["properties"]
    for banned in ("bisection", "newton", "_npv", "sqrt"):
        assert banned not in dumped
    assert "title" not in json.dumps(specs)


def test_missing_description_raises():
    with pytest.raises(ValueError):
        build_specs([PROPERTY_METRICS], {})


def test_irr_module_does_not_import_numpy_or_call_the_network():
    source = (ROOT / "src" / "agent" / "tools" / "property_metrics.py").read_text(encoding="utf-8")
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "numpy" not in source
    assert "numpy" not in requirements
    for name in ("litellm", "urllib", "socket", "httpx", "requests"):
        assert name not in source
