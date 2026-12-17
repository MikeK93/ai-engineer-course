"""Listing card edits and source submission. Public API: `ListingFrozen`, `open_owned`, `edit_card`, `publish`, `unpublish`, `accept_submission`, `extract_listings`.

Address, city, and source text are not card fields. Publish freezes the five
card fields. Unpublish makes them editable again and does not delete the source.
A broker may submit ten sources since UTC midnight. This module does not fetch.
"""

import re
import uuid
from datetime import datetime, timezone
from typing import Literal

from src.agent.domain.listing import Listing, Source

_CARD = frozenset({"price", "noi", "cap_rate", "size", "as_of"})


class ListingFrozen(Exception):
    """Price, NOI, cap rate, size, and as-of stay fixed while the listing is published."""


def open_owned(store, broker_id: str, listing_id: str) -> Listing:
    """The listing this broker owns. KeyError when it is missing or someone else's."""
    current = store.listing(listing_id)
    if current is None or current.broker_id != broker_id:
        raise KeyError(listing_id)
    return current


def edit_card(store, listing_id: str, **fields) -> Listing:
    """Replace the five card fields while the listing is unpublished."""
    if not fields or not set(fields) <= _CARD:
        raise ValueError("card fields only")
    current = _require(store, listing_id)
    if current.published:
        raise ListingFrozen(listing_id)
    updated = current.model_copy(update=fields)
    store.save_listing(updated)
    return updated


def publish(store, listing_id: str) -> Listing:
    """Put the listing in the catalog and freeze its card fields."""
    current = _require(store, listing_id)
    updated = current.model_copy(update={"published": True})
    store.save_listing(updated)
    return updated


def unpublish(store, listing_id: str) -> Listing:
    """Take the listing out of the catalog. The source stays."""
    current = _require(store, listing_id)
    updated = current.model_copy(update={"published": False})
    store.save_listing(updated)
    return updated


_CAP = 10


def accept_submission(
    store,
    *,
    broker_id: str,
    kind: Literal["file", "link"],
    locator: str,
    now: datetime,
) -> Source | None:
    """Store one source, or None when this broker is at ten since UTC midnight."""
    moment = now.astimezone(timezone.utc)
    start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    taken = sum(1 for row in store.sources_for(broker_id) if row.submitted_at >= start)
    if taken >= _CAP:
        return None
    source = Source(
        id=uuid.uuid4().hex,
        broker_id=broker_id,
        kind=kind,
        locator=locator,
        body="",
        submitted_at=moment,
    )
    store.save_source(source)
    return source


_DRAFT = ("address", "city", "price", "noi", "cap_rate", "size", "as_of")
_KEY = re.compile(
    r"(?<![\w>])(address|city|price|noi|cap[-_ ]rate|size|as[-_ ]of)\s*:\s*",
    re.I,
)


def _field_name(token: str) -> str:
    return "_".join(token.strip().lower().replace("-", " ").split())


def extract_listings(text: str) -> list[dict]:
    """One listing from `key: value` fields. Does not read or write the catalog.

    A PDF text layer often puts several fields on one line. Those still split on
    the field names. A tag glued to a key, such as `<p>address:`, is not a field.

    shortcut: one listing per source body, split blocks when a file has more than one property.
    """
    raw: dict[str, str] = {}
    for line in text.splitlines():
        hits = list(_KEY.finditer(line))
        if len(hits) >= 2:
            for index, match in enumerate(hits):
                name = _field_name(match.group(1))
                start = match.end()
                end = hits[index + 1].start() if index + 1 < len(hits) else len(line)
                if name in _DRAFT:
                    raw[name] = line[start:end].strip()
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        name = _field_name(key)
        if name in _DRAFT:
            raw[name] = value.strip()
    if "address" not in raw and "city" not in raw:
        return []
    return [
        {
            "address": raw.get("address", ""),
            "city": raw.get("city", ""),
            "price": _number(raw.get("price")),
            "noi": _number(raw.get("noi")),
            "cap_rate": _number(raw.get("cap_rate")),
            "size": _number(raw.get("size")),
            "as_of": raw.get("as_of") or None,
        }
    ]


def _number(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _require(store, listing_id: str) -> Listing:
    current = store.listing(listing_id)
    if current is None:
        raise KeyError(listing_id)
    return current
