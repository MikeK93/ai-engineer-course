"""`calculate` MCP tool. Public API: `register`."""

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import Field

from src.tools_core.calculate import calculate


def register(server: MCPServer, *, descriptions: dict, **_unused) -> None:
    """Attach `calculate` to `server`. Descriptions are loaded by the composition root."""
    text = descriptions["calculate"]
    params = text["params"]

    @server.tool(
        name="calculate",
        description=text["description"],
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def calculate_tool(
        expression: Annotated[
            str, Field(min_length=1, max_length=200, description=params["expression"])
        ],
    ) -> str:
        # Return ERROR: text (not ToolError) so the agent sees the same string as LocalTools.
        try:
            return _plain(calculate(expression))
        except ValueError as exc:
            return f"ERROR: {exc}"


def _plain(value: int | float) -> str:
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)
