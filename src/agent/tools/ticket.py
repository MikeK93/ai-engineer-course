"""Details request. Public API: `TicketArgs`, `REQUEST_MORE_DETAILS`, `request_more_details`.

The idempotency key is a hash of the tool name, the normalised arguments, and the
session id. The model schema has no field for that key.
"""

import hashlib
import json

from pydantic import BaseModel, ConfigDict

from src.agent.domain.ports import LedgerPort
from src.agent.tools.registry import Args, ToolSpec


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
)


def request_more_details(title: str, body: str, *, ledger: LedgerPort, session_id: str) -> str:
    """Store one ticket. The same call in the same session returns `already_created`."""
    key = _idempotency_key(title, body, session_id)
    if ledger.find(key) is not None:
        return "already_created"
    ledger.append(
        {
            "key": key,
            "tool": "request_more_details",
            "title": title,
            "body": body,
            "session_id": session_id,
        }
    )
    return "created"


def _idempotency_key(title: str, body: str, session_id: str) -> str:
    material = json.dumps(
        ["request_more_details", {"body": body, "title": title}, session_id],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
