"""Map a schema extraction onto one listing row. Public API: `apply_schema`, `upsert_schema`, `live_extract`.

`live_extract` calls `src.llm.complete`, the structured call `src.pipeline.process` uses,
then validates that JSON as `RealEstateListing`. It needs a live model.
`apply_schema` fills a new or unpublished row. `upsert_schema` replaces extracted
values on a re-upload, including a published row. Tests pass a fake into `run_job`.
"""

import os
import uuid

from pydantic import ValidationError

from src.agent.domain.listing import Listing
from src.schema import RealEstateListing


def live_extract(text: str) -> RealEstateListing:
    """One structured completion for `text`. Same call `src.pipeline.process` makes.

    shortcut: no repair turn, call `src.pipeline.process` when bad JSON shows up in ingest.
    """
    from src.config import RunConfig, latest_prompt_version
    from src.documents import Document
    from src.llm import build_messages, complete
    from src.prompts import load_prompt

    model = os.environ.get("EXTRACT_MODEL", "").strip() or "openrouter/openai/gpt-4o-mini"
    cfg = RunConfig(
        name="ingest",
        model=model,
        model_env="EXTRACT_MODEL",
        input_mode="text",
        prompt_version=latest_prompt_version(),
        temperature=0.0,
    )
    messages = build_messages(load_prompt(cfg.prompt_version), Document("upload", text=text))
    result = complete(cfg, messages)
    try:
        return RealEstateListing.model_validate_json(result.content or "")
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc


def apply_schema(
    row: Listing | None,
    extracted: RealEstateListing,
    *,
    broker_id: str,
    source_id: str,
) -> Listing:
    """Schema columns on `row`, or a new unpublished listing.

    Address, city, and price fill only when the card left them empty.
    NOI, cap rate, size, and as-of are left as they are. A published row is unchanged.
    """
    if row is not None and row.published:
        return row
    fields = _columns(extracted)
    address, city, price = _card_place(extracted)
    if row is None:
        return Listing(
            id=uuid.uuid4().hex,
            broker_id=broker_id,
            source_id=source_id,
            address=address,
            city=city,
            price=price,
            published=False,
            **fields,
        )
    update = dict(fields)
    if not row.address.strip() and address:
        update["address"] = address
    if not row.city.strip() and city:
        update["city"] = city
    if row.price is None and price is not None:
        update["price"] = price
    return row.model_copy(update=update)


def upsert_schema(row: Listing, extracted: RealEstateListing) -> Listing:
    """Extracted values replace stored ones. A null does not clear a stored value.

    Address, city, and price are replaced when the extraction states them.
    NOI, cap rate, card size, and as-of stay. Published stays as it is.
    """
    update = {key: value for key, value in _columns(extracted).items() if value is not None}
    address, city, price = _card_place(extracted)
    if address:
        update["address"] = address
    if city:
        update["city"] = city
    if price is not None:
        update["price"] = price
    if not update:
        return row
    return row.model_copy(update=update)


def _columns(extracted: RealEstateListing) -> dict:
    size = extracted.size
    return {
        "name": _text(extracted.name),
        "deal_type": _text(extracted.deal_type),
        "property_type": _text(extracted.type),
        "type_other": _text(extracted.type_other),
        "total_price": _amount(extracted),
        "size_sqft": None if size is None or size.sf is None else float(size.sf),
        "condition": _text(extracted.condition),
        "region": _text(extracted.location.state) if extracted.location else None,
        "postal_code": _text(extracted.location.zip) if extracted.location else None,
        "amenities": _amenities(extracted.amenities),
        "seller": _text(extracted.seller),
    }


def _card_place(extracted: RealEstateListing) -> tuple[str, str, float | None]:
    """Street and city from `location`. Asking price is `total_price.amount`."""
    location = extracted.location
    if location is None:
        return "", "", _amount(extracted)
    streets = [part.strip() for part in (location.street1, location.street2) if part and part.strip()]
    return ", ".join(streets), (location.city or "").strip(), _amount(extracted)


def _amount(extracted: RealEstateListing) -> float | None:
    total = extracted.total_price
    if total is None or total.amount is None:
        return None
    return float(total.amount)


def _amenities(items: list[str]) -> str | None:
    names = [item.strip() for item in items if item and item.strip()]
    if not names:
        return None
    return ", ".join(names)


def _text(value) -> str | None:
    if value is None:
        return None
    raw = value.value if hasattr(value, "value") else value
    text = str(raw).strip()
    return text or None
