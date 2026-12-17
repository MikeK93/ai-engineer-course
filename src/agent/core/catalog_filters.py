"""Catalog filters from plain language. Public API: `catalog_filters`, `filters_from_completion`.

`catalog_filters` reads the field words price, NOI, cap rate, size, as-of, address, and city.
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
    ("price", "price"),
    ("noi", "noi"),
    ("size", "size"),
    ("address", "address"),
    ("city", "city"),
)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_NUMERIC = frozenset({"price", "noi", "cap_rate", "size"})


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
    found.sort()
    picked: list[tuple[int, int, str]] = []
    cursor = -1
    for at, end, name in found:
        if at < cursor:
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
    return out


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
    for name in ("price", "noi", "cap_rate", "size", "as_of", "address", "city"):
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
