"""Published catalog search. Public API: `search_catalog`, `read_card`.

The injection check runs before a model call, before filters, and before
`catalog`. A hit writes one guardrail event and does not read the catalog.
One completion maps the sentence onto a catalog filter. Bounds use `<=` and
`>=`. Exact fields compare equal. A failed call, a timeout, or JSON that is
not an object uses `catalog_filters`.
"""

import asyncio
from datetime import datetime
from pathlib import Path

from src.agent.core.catalog_filters import catalog_filters, filters_from_completion
from src.agent.core.guardrail_events import record_event
from src.agent.core.injection import reject_prompt_injection
from src.agent.core.pii_mask import mask_pii
from src.agent.domain.catalog_filter import CatalogFilter
from src.agent.domain.listing import Listing
from src.agent.domain.ports import AsyncLlmPort
from src.agent.domain.types import Message

_MAP_SECONDS = 8
_PROMPT = (
    Path(__file__).resolve().parents[3]
    / "prompts"
    / "agent"
    / "catalog-filter"
    / "v3"
    / "system.txt"
)


async def search_catalog(
    listings,
    events,
    question: str,
    time: datetime,
    llm: AsyncLlmPort | None = None,
) -> tuple[list[Listing], dict[str, float | str]]:
    """Published listings and the filters that were applied.

    A known injection returns no listings and no filters.
    """
    if reject_prompt_injection(question):
        record_event(
            events,
            time=time,
            kind="injection",
            listing_id=None,
            outcome="rejected",
            question=question,
            session_id=None,
        )
        return [], {}
    selected = await _mapped_filters(llm, question)
    if selected is None:
        selected = catalog_filters(question)
    rows = [row for row in listings.catalog() if _matches(row, selected)]
    return rows, selected.model_dump(exclude_none=True)


def read_card(listings, listing_id: str) -> Listing | None:
    """The published listing, or None when it is missing or still unpublished."""
    row = listings.listing(listing_id)
    if row is None or not row.published:
        return None
    return row


async def _mapped_filters(
    llm: AsyncLlmPort | None, question: str
) -> CatalogFilter | None:
    if llm is None:
        return None
    prompt = _PROMPT.read_text(encoding="utf-8").strip()
    try:
        reply = await asyncio.wait_for(
            llm.achat(
                [
                    Message(role="system", content=prompt),
                    Message(role="user", content=mask_pii(question)),
                ],
                [],
            ),
            _MAP_SECONDS,
        )
    except Exception:
        return None
    return filters_from_completion(getattr(reply, "content", None))


def _matches(row: Listing, selected: CatalogFilter) -> bool:
    for name in CatalogFilter.model_fields:
        expected = getattr(selected, name)
        if expected is None:
            continue
        if name.startswith("max_"):
            actual = _stored_number(row, name.removeprefix("max_"))
            if actual is None or actual > expected:
                return False
            continue
        if name.startswith("min_"):
            actual = _stored_number(row, name.removeprefix("min_"))
            if actual is None or actual < expected:
                return False
            continue
        actual = getattr(row, name, None)
        if isinstance(expected, str):
            if name == "amenities" and isinstance(actual, list):
                if not any(
                    isinstance(item, str) and item.casefold() == expected.casefold()
                    for item in actual
                ):
                    return False
            elif not isinstance(actual, str) or actual.casefold() != expected.casefold():
                return False
        elif actual != expected:
            return False
    return True


def _stored_number(row: Listing, name: str) -> float | None:
    actual = getattr(row, name, None)
    if isinstance(actual, bool) or not isinstance(actual, (int, float)):
        return None
    return float(actual)
