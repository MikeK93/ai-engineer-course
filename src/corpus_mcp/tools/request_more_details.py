"""`request_more_details` MCP tool. Public API: `register`."""

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.context import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from src.corpus_mcp.audit import AuditLedger
from src.corpus_mcp.confirm import confirm_write
from src.corpus_mcp.policy import DENIED, Denied, authorize
from src.tools_core.ticket import Ledger, request_more_details


def register(
    server: MCPServer,
    *,
    descriptions: dict,
    ledger: Ledger,
    caller: str,
    role: str = "writer",
    audit: AuditLedger | None = None,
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
    async def request_more_details_tool(
        title: Annotated[str, Field(min_length=1, description=params["title"])],
        body: Annotated[str, Field(min_length=1, description=params["body"])],
        ctx: Context,
    ) -> str:
        args = {"title": title, "body": body}
        try:
            authorize(role, "request_more_details")
        except Denied:
            if audit is not None:
                audit.record(role=role, tool="request_more_details", args=args, decision="denied")
            raise ToolError(DENIED) from None
        refused, decision = await confirm_write(ctx, "request_more_details", args)
        if refused is not None:
            if audit is not None:
                audit.record(role=role, tool="request_more_details", args=args, decision=decision)
            return refused
        status = request_more_details(title, body, ledger=ledger, session_id=caller)
        if audit is not None:
            audit.record(
                role=role,
                tool="request_more_details",
                args=args,
                decision="duplicate" if status == "already_created" else "confirmed",
            )
        return status
