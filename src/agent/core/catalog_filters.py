"""Catalog filters from plain language. Public API: `catalog_filters`, `filters_from_completion`.

`catalog_filters` reads field words and bound phrases (under, over, at least, at most,
min, max). A bare bound such as "under 10000" is size. `$` or a scale word is price.
`%` is cap rate. It then applies known values for deal_type, property_type, condition,
and region (``in <place>``).
Words that name none of those fields add no filter. It does not call a model.
`filters_from_completion` keeps known fields from one JSON object.
"""

import json
import math
import re

from src.agent.domain.catalog_filter import NUMBER_FIELDS, TEXT_FIELDS, CatalogFilter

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


def catalog_filters(text: str) -> CatalogFilter:
    """Filters named in `text`. A sentence that names none of the fields is empty.

    shortcut: a value runs until the next field word, so leftover words stay on city or address.
    """
    bounds, spans = _bound_map(text)
    named = _named_filters(_blank(text, spans))
    named.update(bounds)
    return CatalogFilter.model_validate(named)


def _named_filters(text: str) -> dict[str, float | str]:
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
                if name == "cap_rate" and re.search(r"%|\bpercent\b", raw, re.IGNORECASE):
                    number /= 100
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


def filters_from_completion(content: str | None) -> CatalogFilter | None:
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
    for name in NUMBER_FIELDS | TEXT_FIELDS:
        if name not in payload:
            continue
        value = payload[name]
        if name in NUMBER_FIELDS:
            number = _json_number(value)
            if number is not None:
                out[name] = number
        elif isinstance(value, str) and value.strip():
            out[name] = value.strip()
    return CatalogFilter.model_validate(out)


_OP = (
    r"at\s+most|at\s+least|less\s+than|more\s+than|up\s+to|"
    r"maximum|minimum|under|below|over|above|max|min"
)
_FIELD = r"size\s+sqft|total\s+price|cap\s+rate|price|noi|size"
_UNIT = r"%|percent\b|sq\.?\s*ft\b|square\s+feet\b|sqft\b|sf\b"
_NUM = r"\$?\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:million|thousand|billion)\b|[kmb]\b)?"
_MAX_OP = frozenset({"under", "below", "at most", "less than", "up to", "max", "maximum"})
_MIN_OP = frozenset({"over", "above", "at least", "more than", "min", "minimum"})
_SCALE = {
    "k": 1_000.0,
    "thousand": 1_000.0,
    "m": 1_000_000.0,
    "million": 1_000_000.0,
    "b": 1_000_000_000.0,
    "billion": 1_000_000_000.0,
}
_FIELD_NAME = {
    "price": "price",
    "cap rate": "cap_rate",
    "size": "size",
    "noi": "noi",
    "total price": "total_price",
    "size sqft": "size_sqft",
}
_BOUND_RE = (
    re.compile(
        rf"(?<![A-Za-z])(?P<op>{_OP})(?![A-Za-z])\s+"
        rf"(?:(?<![A-Za-z])(?P<field>{_FIELD})(?![A-Za-z])\s+)?"
        rf"(?P<num>{_NUM})(?:\s*(?P<unit>{_UNIT}))?",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?<![A-Za-z])(?P<field>{_FIELD})(?![A-Za-z])\s+"
        rf"(?<![A-Za-z])(?P<op>{_OP})(?![A-Za-z])\s+"
        rf"(?P<num>{_NUM})(?:\s*(?P<unit>{_UNIT}))?",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?<![A-Za-z0-9])(?P<num>{_NUM})(?:\s*(?P<unit>{_UNIT}))?\s+"
        rf"(?P<op>maximum|minimum|max|min)(?![A-Za-z])"
        rf"(?:\s+(?<![A-Za-z])(?P<field>{_FIELD})(?![A-Za-z]))?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?<![A-Za-z])cap\s+rate\s+(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?:%|percent)\s*\+",
        re.IGNORECASE,
    ),
)


def _bound_map(text: str) -> tuple[dict[str, float], list[tuple[int, int]]]:
    found: list[tuple[int, int, str, float]] = []
    for pattern in _BOUND_RE:
        for match in pattern.finditer(text):
            parsed = _read_bound(match)
            if parsed is None:
                continue
            key, value = parsed
            found.append((match.start(), match.end(), key, value))
    found.sort(key=lambda row: (row[0], -(row[1] - row[0])))
    chosen: list[tuple[int, int, str, float]] = []
    for start, end, key, value in found:
        if any(start < kept_end and end > kept_start for kept_start, kept_end, _key, _value in chosen):
            continue
        chosen.append((start, end, key, value))
    out: dict[str, float] = {}
    spans: list[tuple[int, int]] = []
    for start, end, key, value in chosen:
        out.setdefault(key, value)
        spans.append((start, end))
    return out, spans


def _read_bound(match: re.Match) -> tuple[str, float] | None:
    groups = match.groupdict()
    amount = _amount(groups.get("num") or "")
    if amount is None:
        return None
    if "op" not in groups:
        return "min_cap_rate", amount / 100
    side = _side(groups["op"])
    if side is None:
        return None
    kind = _kind(groups.get("field"), groups.get("num") or "", groups.get("unit"))
    if kind is None:
        return None
    if kind == "cap_rate" and _percent(groups.get("num") or "", groups.get("unit")):
        amount /= 100
    return f"{side}_{kind}", amount


def _side(op: str) -> str | None:
    folded = re.sub(r"\s+", " ", op.casefold())
    if folded in _MAX_OP:
        return "max"
    if folded in _MIN_OP:
        return "min"
    return None


def _kind(field: str | None, raw: str, unit: str | None) -> str | None:
    if field:
        return _FIELD_NAME.get(re.sub(r"\s+", " ", field.casefold()))
    if _percent(raw, unit):
        return "cap_rate"
    if unit and re.search(r"ft|feet|sqft|(?<![A-Za-z])sf\b", unit, re.IGNORECASE):
        return "size"
    if re.search(r"\$|(?:million|thousand|billion)\b|[kmb]\b", raw, re.IGNORECASE):
        return "price"
    return "size"


def _percent(raw: str, unit: str | None) -> bool:
    blob = f"{raw} {unit or ''}"
    return re.search(r"%|percent", blob, re.IGNORECASE) is not None


def _amount(raw: str) -> float | None:
    match = re.search(
        r"\$?\s*(\d[\d,]*(?:\.\d+)?)(?:\s*(million|thousand|billion)\b|([kmb])\b)?",
        raw,
        re.IGNORECASE,
    )
    if match is None:
        return None
    number = float(match.group(1).replace(",", ""))
    scale = (match.group(2) or match.group(3) or "").casefold()
    if scale:
        number *= _SCALE[scale]
    return number


def _blank(text: str, spans: list[tuple[int, int]]) -> str:
    if not spans:
        return text
    chars = list(text)
    for start, end in spans:
        for index in range(max(start, 0), min(end, len(chars))):
            chars[index] = " "
    return "".join(chars)


def _json_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number