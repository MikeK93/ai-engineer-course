"""`property_metrics` MCP tool. Public API: `register`."""

from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import Field

from src.tools_core.property_metrics import PropertyMetricsError, property_metrics


def register(server: MCPServer, *, descriptions: dict, **_unused) -> None:
    """Attach `property_metrics` to `server`. Descriptions are loaded by the composition root."""
    text = descriptions["property_metrics"]
    params = text["params"]

    @server.tool(
        name="property_metrics",
        description=text["description"],
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def property_metrics_tool(
        operation: Annotated[
            Literal["noi", "cap_rate", "cash_on_cash", "equity_multiple", "irr"],
            Field(description=params["operation"]),
        ],
        income: Annotated[float | None, Field(description=params["income"])] = None,
        operating_expenses: Annotated[
            float | None, Field(description=params["operating_expenses"])
        ] = None,
        noi: Annotated[float | None, Field(description=params["noi"])] = None,
        price: Annotated[float | None, Field(description=params["price"])] = None,
        annual_pre_tax_cash_flow: Annotated[
            float | None, Field(description=params["annual_pre_tax_cash_flow"])
        ] = None,
        equity_invested: Annotated[
            float | None, Field(description=params["equity_invested"])
        ] = None,
        total_distributions: Annotated[
            float | None, Field(description=params["total_distributions"])
        ] = None,
        cash_flows: Annotated[
            list[float] | None, Field(description=params["cash_flows"])
        ] = None,
        period: Annotated[
            Literal["annual", "monthly"] | None, Field(description=params["period"])
        ] = None,
    ) -> str:
        payload = {
            "operation": operation,
            "income": income,
            "operating_expenses": operating_expenses,
            "noi": noi,
            "price": price,
            "annual_pre_tax_cash_flow": annual_pre_tax_cash_flow,
            "equity_invested": equity_invested,
            "total_distributions": total_distributions,
            "cash_flows": cash_flows,
            "period": period,
        }
        compact = {key: value for key, value in payload.items() if value is not None}
        result = property_metrics(compact)
        if isinstance(result, PropertyMetricsError):
            return f"ERROR: {result.code}: {result.message}"
        text_out = _plain(result.value)
        if result.period:
            text_out = f"{text_out} per {result.period} period"
        return text_out


def _plain(value: int | float) -> str:
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)
