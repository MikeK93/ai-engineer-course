"""`request_more_details` MCP tool. Public API: `register`. Not enabled until P5.15."""

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import Field

from src.tools_core.ticket import Ledger, request_more_details


def register(
    server: MCPServer,
    *,
    descriptions: dict,
    ledger: Ledger,
    caller: str,
    **_unused,
) -> None:
    """Attach `request_more_details`. Receives its ledger; does not open one."""
    text = descriptions["request_more_details"]
    params = text["params"]

    @server.tool(
        name="request_more_details",
        description=text["description"],
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    def request_more_details_tool(
        title: Annotated[str, Field(min_length=1, description=params["title"])],
        body: Annotated[str, Field(min_length=1, description=params["body"])],
    ) -> str:
        return request_more_details(title, body, ledger=ledger, session_id=caller)
