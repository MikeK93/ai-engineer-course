"""Offer ledger logic. Stdlib only. Shared by the agent and (later) MCP."""

from __future__ import annotations

import hashlib
import json

from src.tools_core.ticket import Ledger


def submit_offer(
    property: str,
    price: float | int,
    terms: str,
    *,
    ledger: Ledger,
    session_id: str,
) -> str:
    """Store one offer. The same normalised call in the same session returns `already_created`."""
    prop = property.strip()
    term = terms.strip()
    amount = _normalise_price(price)
    key = _idempotency_key(prop, amount, term, session_id)
    if ledger.find(key) is not None:
        return "already_created"
    ledger.append(
        {
            "key": key,
            "tool": "submit_offer",
            "property": prop,
            "price": amount,
            "terms": term,
            "session_id": session_id,
        }
    )
    return "created"


def _normalise_price(price: float | int) -> float | int:
    value = float(price)
    if value.is_integer():
        return int(value)
    return value


def _idempotency_key(property: str, price: float | int, terms: str, session_id: str) -> str:
    material = json.dumps(
        ["submit_offer", {"price": price, "property": property, "terms": terms}, session_id],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
