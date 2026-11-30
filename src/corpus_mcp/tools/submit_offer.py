"""`submit_offer` MCP tool. Public API: `register`."""

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.context import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from src.corpus_mcp.audit import AuditLedger
from src.corpus_mcp.confirm import confirm_write
from src.corpus_mcp.policy import DENIED, Denied, authorize
from src.tools_core.offer import submit_offer
from src.tools_core.ticket import Ledger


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
    async def submit_offer_tool(
        property: Annotated[str, Field(min_length=1, description=params["property"])],
        price: Annotated[float, Field(gt=0, description=params["price"])],
        terms: Annotated[str, Field(min_length=1, description=params["terms"])],
        ctx: Context,
    ) -> str:
        args = {"property": property, "price": price, "terms": terms}
        try:
            authorize(role, "submit_offer")
        except Denied:
            if audit is not None:
                audit.record(role=role, tool="submit_offer", args=args, decision="denied")
            raise ToolError(DENIED) from None
        refused, decision = await confirm_write(ctx, "submit_offer", args)
        if refused is not None:
            if audit is not None:
                audit.record(role=role, tool="submit_offer", args=args, decision=decision)
            return refused
        status = submit_offer(property, price, terms, ledger=ledger, session_id=caller)
        if audit is not None:
            audit.record(
                role=role,
                tool="submit_offer",
                args=args,
                decision="duplicate" if status == "already_created" else "confirmed",
            )
        return status
