"""Catalog filters from plain language. Public API: `catalog_filters`, `filters_from_completion`.

`catalog_filters` reads field words: name, deal type, property type, type other, total price,
size sqft, condition, region, postal code, amenities, seller, and price, NOI, cap rate, size,
as-of, address, city. It then applies known values for deal_type, property_type, condition,
and region (``in <place>``).
Words that name none of those fields add no filter. It does not call a model.
`filters_from_completion` keeps known fields from one JSON object.
"""

import json
import math
import re

_PHRASES = (
    ("cap rate", "cap_rate"),
    ("as-of", "as_of"),
    ("as of", "as_of"),
    ("total price", "total_price"),
    ("size sqft", "size_sqft"),
    ("deal type", "deal_type"),
    ("property type", "property_type"),
    ("type other", "type_other"),
    ("postal code", "postal_code"),
    ("price", "price"),
    ("noi", "noi"),
    ("size", "size"),
    ("address", "address"),
    ("city", "city"),
    ("name", "name"),
    ("condition", "condition"),
    ("region", "region"),
    ("amenities", "amenities"),
    ("seller", "seller"),
)
_HINT_PHRASES = (
    ("for sale", "deal_type", "sale"),
    ("for lease", "deal_type", "lease"),
    ("mixed use", "property_type", "mixed_use"),
    ("new build", "condition", "new_build"),
    ("under construction", "condition", "under_construction"),
    ("needs renovation", "condition", "needs_renovation"),
    ("multifamily", "property_type", "multifamily"),
    ("industrial", "property_type", "industrial"),
    ("hospitality", "property_type", "hospitality"),
    ("commercial", "property_type", "commercial"),
    ("agricultural", "property_type", "agricultural"),
    ("residential", "property_type", "residential"),
    ("warehouse", "property_type", "warehouse"),
    ("building", "property_type", "building"),
    ("renovated", "condition", "renovated"),
    ("office", "property_type", "office"),
    ("retail", "property_type", "retail"),
    ("lease", "deal_type", "lease"),
    ("hotel", "property_type", "hotel"),
    ("other", "property_type", "other"),
    ("sale", "deal_type", "sale"),
    ("land", "property_type", "land"),
)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_IN_REGION = re.compile(r"\bin\s+([A-Za-z][\w'-]*(?:\s+[A-Za-z][\w'-]*)*)", re.IGNORECASE)
_NUMERIC = frozenset({"price", "noi", "cap_rate", "size", "total_price", "size_sqft"})
_TEXT = frozenset(
    {
        "as_of",
        "address",
        "city",
        "name",
        "deal_type",
        "property_type",
        "type_other",
        "condition",
        "region",
        "postal_code",
        "amenities",
        "seller",
    }
)
_KNOWN = _NUMERIC | _TEXT


def catalog_filters(text: str) -> dict[str, float | str]:
    """Filters named in `text`. A sentence that names none of the fields is empty.

    shortcut: a value runs until the next field word, so leftover words stay on city or address.
    """
    folded = text.casefold()
    found: list[tuple[int, int, str]] = []
    for phrase, name in _PHRASES:
        start = 0
        while start < len(folded):
            at = folded.find(phrase, start)
            if at < 0:
                break
            end = at + len(phrase)
            if _bound(folded, at, end):
                found.append((at, end, name))
                start = end
            else:
                start = at + 1
    found.sort(key=lambda row: (row[0], -row[1]))
    picked: list[tuple[int, int, str]] = []
    cursor = -1
    for at, end, name in found:
        if at < cursor:
            continue
        if picked and picked[-1][0] == at:
            continue
        picked.append((at, end, name))
        cursor = end
    out: dict[str, float | str] = {}
    for index, (_at, end, name) in enumerate(picked):
        stop = picked[index + 1][0] if index + 1 < len(picked) else len(text)
        raw = text[end:stop].strip(" \t:,")
        if name in _NUMERIC:
            number = _number(raw)
            if number is not None:
                out.setdefault(name, number)
        elif raw.strip(" ,."):
            out.setdefault(name, raw.strip(" ,."))
    _apply_value_hints(text, folded, out)
    return out


def _apply_value_hints(text: str, folded: str, out: dict[str, float | str]) -> None:
    ordered = sorted(_HINT_PHRASES, key=lambda row: len(row[0]), reverse=True)
    hints: list[tuple[int, int, str, str]] = []
    for phrase, field, value in ordered:
        if field in out:
            continue
        start = 0
        while start < len(folded):
            at = folded.find(phrase, start)
            if at < 0:
                break
            end = at + len(phrase)
            if _bound(folded, at, end):
                hints.append((at, end, field, value))
                start = end
            else:
                start = at + 1
    hints.sort()
    cursor = -1
    for at, end, field, value in hints:
        if at < cursor:
            continue
        out.setdefault(field, value)
        cursor = end
    if "region" not in out:
        match = _IN_REGION.search(text)
        if match is not None:
            place = match.group(1).strip(" ,.")
            if place:
                out.setdefault("region", place)


def _bound(text: str, start: int, end: int) -> bool:
    before = start == 0 or not text[start - 1].isalnum()
    after = end == len(text) or not text[end].isalnum()
    return before and after


def _number(raw: str) -> float | None:
    match = _NUMBER.search(raw)
    if match is None:
        return None
    return float(match.group(0).replace(",", ""))


def filters_from_completion(content: str | None) -> dict[str, float | str] | None:
    """Known filters in one model completion.

    None when `content` is not a JSON object, so the caller can use `catalog_filters`.
    Unknown keys and values of the wrong type are dropped. An empty object is no filters.
    """
    if content is None or not content.strip():
        return None
    try:
        payload = json.loads(content.strip())
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    out: dict[str, float | str] = {}
    for name in _KNOWN:
        if name not in payload:
            continue
        value = payload[name]
        if name in _NUMERIC:
            number = _json_number(value)
            if number is not None:
                out[name] = number
        elif isinstance(value, str) and value.strip():
            out[name] = value.strip()
    return out


def _json_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number