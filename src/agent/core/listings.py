"""Listing card edits and source submission. Public API: `ListingFrozen`, `open_owned`, `edit_card`, `publish`, `unpublish`, `SUBMISSION_CAP`, `submissions_used`, `accept_submission`, `extract_listings`, `corpus_listing`, `missing_place`.

Address, city, and source text are not card fields. Publish freezes the card.
Unpublish makes it editable again and does not delete the source.
A broker may submit ten sources since UTC midnight, or since a later floor.
None are accepted while submissions are blocked. This module does not fetch.
"""

import re
import uuid
from datetime import datetime, timezone
from typing import Literal

from src.agent.domain.listing import Listing, Source

_CARD = frozenset(
    {
        "price",
        "noi",
        "cap_rate",
        "size",
        "as_of",
        "name",
        "deal_type",
        "property_type",
        "type_other",
        "total_price",
        "size_sqft",
        "condition",
        "region",
        "postal_code",
        "amenities",
        "seller",
    }
)


class ListingFrozen(Exception):
    """Card fields stay fixed while the listing is published."""


def open_owned(store, broker_id: str, listing_id: str) -> Listing:
    """The listing this broker owns. KeyError when it is missing or someone else's."""
    current = store.listing(listing_id)
    if current is None or current.broker_id != broker_id:
        raise KeyError(listing_id)
    return current


def remove_listing(store, account_id: str, listing_id: str, *, admin: bool = False) -> None:
    """Delete one listing. An admin may drop any broker row; others only their own."""
    current = store.listing(listing_id)
    if current is None or (current.broker_id != account_id and not admin):
        raise KeyError(listing_id)
    store.delete_listing(listing_id)


def edit_card(store, listing_id: str, **fields) -> Listing:
    """Replace card fields while the listing is unpublished."""
    if not fields or not set(fields) <= _CARD:
        raise ValueError("card fields only")
    current = _require(store, listing_id)
    if current.published:
        raise ListingFrozen(listing_id)
    updated = current.model_copy(update=fields)
    store.save_listing(updated)
    return updated


def publish(store, listing_id: str) -> Listing:
    """Put the listing in the catalog and freeze the card."""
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


SUBMISSION_CAP = 10


def submissions_used(
    store,
    broker_id: str,
    now: datetime,
    *,
    since: datetime | None = None,
) -> int:
    """Sources since UTC midnight, or since `since` when that is later the same day."""
    moment = now.astimezone(timezone.utc)
    start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    if since is not None:
        floor = since.astimezone(timezone.utc)
        if floor > start:
            start = floor
    return sum(1 for row in store.sources_for(broker_id) if row.submitted_at >= start)


def accept_submission(
    store,
    *,
    broker_id: str,
    kind: Literal["file", "link"],
    locator: str,
    now: datetime,
    since: datetime | None = None,
    blocked: bool = False,
) -> Source | None:
    """Store one source, or None when this broker is at the cap or blocked."""
    if blocked:
        return None
    moment = now.astimezone(timezone.utc)
    if submissions_used(store, broker_id, moment, since=since) >= SUBMISSION_CAP:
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


_PROVINCES = (
    "Newfoundland and Labrador",
    "Prince Edward Island",
    "British Columbia",
    "Nova Scotia",
    "New Brunswick",
    "Saskatchewan",
    "Manitoba",
    "Alberta",
    "Ontario",
    "Quebec",
    "Québec",
    "Nunavut",
    "Northwest Territories",
    "Yukon",
)
_AS_OF = re.compile(r"^[A-Za-z]+ \d{1,2}, \d{4}$")


def corpus_listing(text: str) -> dict | None:
    """One listing from indexed text. None when `text` is blank.

    Labeled `address:` / `city:` fields win. Otherwise the head-office line is
    the address, and the city is the place named before a province in that line.
    Price, NOI, cap rate, and size stay empty unless a labeled field states them.
    """
    if not text.strip():
        return None
    found = extract_listings(text)
    if found:
        return found[0]
    address = _labeled_value(text, "head office")
    dated = _labeled_value(text, "date")
    return {
        "address": address,
        "city": _city_before_province(address),
        "price": None,
        "noi": None,
        "cap_rate": None,
        "size": None,
        "as_of": dated if _AS_OF.match(dated) else None,
    }


def missing_place(draft: dict) -> list[str]:
    """Address and city the desk shows, when the text did not state them."""
    missing = []
    if not str(draft.get("address") or "").strip():
        missing.append("address")
    if not str(draft.get("city") or "").strip():
        missing.append("city")
    return missing


def _labeled_value(text: str, label: str) -> str:
    pattern = re.compile(rf"(?i)(?<![\w]){re.escape(label)}\s*:\s*")
    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = pattern.search(line)
        if not match:
            continue
        value = _plain(line[match.end() :])
        if value:
            return value
        for follow in lines[index + 1 : index + 3]:
            value = _plain(follow)
            if value:
                return value
    return ""


_NEXT_LABEL = re.compile(r"\s+(?=[A-Z][A-Za-z]*(?: [A-Za-z]+){0,5}:)")


def _plain(value: str) -> str:
    value = " ".join(value.replace("*", "").strip().strip("|").split())
    cut = _NEXT_LABEL.search(value)
    if cut:
        value = value[: cut.start()].strip()
    return value


def _city_before_province(address: str) -> str:
    for province in _PROVINCES:
        marker = ", " + province
        at = address.find(marker)
        if at == -1:
            continue
        city = address[:at].split(",")[-1].strip()
        if city:
            return city
    return ""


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
