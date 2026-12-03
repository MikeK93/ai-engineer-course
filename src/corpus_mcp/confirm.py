"""Server-owned write confirmation via MCP elicitation. Public API: `ConfirmForm`, `confirm_write`."""

from __future__ import annotations

import json
from typing import Any, Literal

from mcp.server.elicitation import AcceptedElicitation, CancelledElicitation, DeclinedElicitation
from mcp.server.mcpserver.context import Context
from mcp.shared.exceptions import MCPError, NoBackChannelError
from pydantic import BaseModel, Field

from src.corpus_mcp.policy import needs_confirmation

ConfirmDecision = Literal["confirmed", "declined", "cancelled", "unsupported"]


class ConfirmForm(BaseModel):
    """Flat elicitation schema. Only `confirm=True` approves the write."""

    confirm: bool = Field(description="True to approve the write; false to refuse")


async def confirm_write(
    ctx: Context, tool: str, args: dict[str, Any]
) -> tuple[str | None, ConfirmDecision]:
    """Ask the client before a write.

    Returns `(None, "confirmed")` when approved, else `(ERROR: text, decision)`.
    Fail closed: unsupported clients, decline, cancel, or confirm=False refuse.
    Never auto-approves. Confirmation need comes from `policy.needs_confirmation`.
    """
    if not needs_confirmation(tool):
        return None, "confirmed"
    message = f"Confirm {tool} with args {json.dumps(args, sort_keys=True, ensure_ascii=False)}?"
    try:
        result = await ctx.elicit(message, ConfirmForm)
    except (MCPError, NoBackChannelError) as exc:
        return f"ERROR: confirmation unavailable ({exc})", "unsupported"
    except Exception as exc:  # pragma: no cover
        return f"ERROR: confirmation unavailable ({type(exc).__name__}: {exc})", "unsupported"
    if isinstance(result, AcceptedElicitation) and result.data.confirm is True:
        return None, "confirmed"
    if isinstance(result, DeclinedElicitation):
        return "ERROR: confirmation declined", "declined"
    if isinstance(result, CancelledElicitation):
        return "ERROR: confirmation cancelled", "cancelled"
    return "ERROR: confirmation declined", "declined"
