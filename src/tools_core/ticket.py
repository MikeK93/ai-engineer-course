"""Details-request ledger logic. Stdlib only. Shared by the agent and (later) MCP."""

from __future__ import annotations

import hashlib
import json
from typing import Protocol


class Ledger(Protocol):
    def append(self, record: dict) -> None: ...

    def find(self, key: str) -> dict | None: ...


def request_more_details(title: str, body: str, *, ledger: Ledger, session_id: str) -> str:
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
