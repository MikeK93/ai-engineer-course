"""Details request. Public API: `TicketArgs`, `REQUEST_MORE_DETAILS`, `request_more_details`.

The idempotency key is a hash of the tool name, the normalised arguments, and the
session id. The model schema has no field for that key.
"""

from pydantic import BaseModel, ConfigDict

from src.agent.domain.ports import LedgerPort
from src.agent.tools.registry import Args, ToolSpec
from src.tools_core.ticket import request_more_details as _request_more_details


class TicketArgs(Args):
    title: str
    body: str


class _TicketResult(BaseModel):
    """Success shape. `already_created` is the repeat, not a second ticket."""

    model_config = ConfigDict(extra="forbid")

    status: str


REQUEST_MORE_DETAILS = ToolSpec(
    name="request_more_details",
    args_model=TicketArgs,
    tool_result=_TicketResult,
    safe=False,
    side_effect=True,
    untrusted=True,
)


def request_more_details(title: str, body: str, *, ledger: LedgerPort, session_id: str) -> str:
    """Store one ticket. The same call in the same session returns `already_created`."""
    return _request_more_details(title, body, ledger=ledger, session_id=session_id)
