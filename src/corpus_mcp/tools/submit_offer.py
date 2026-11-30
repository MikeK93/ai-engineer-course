"""`submit_offer` MCP tool. Public API: `register`."""

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import Field

from src.tools_core.offer import submit_offer
from src.tools_core.ticket import Ledger


def register(
    server: MCPServer,
    *,
    descriptions: dict,
    ledger: Ledger,
    caller: str,
    **_unused,
) -> None:
    """Attach `submit_offer`. Receives its ledger; does not open one."""
    text = descriptions["submit_offer"]
    params = text["params"]

    @server.tool(
        name="submit_offer",
        description=text["description"],
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    def submit_offer_tool(
        property: Annotated[str, Field(min_length=1, description=params["property"])],
        price: Annotated[float, Field(gt=0, description=params["price"])],
        terms: Annotated[str, Field(min_length=1, description=params["terms"])],
    ) -> str:
        return submit_offer(property, price, terms, ledger=ledger, session_id=caller)
