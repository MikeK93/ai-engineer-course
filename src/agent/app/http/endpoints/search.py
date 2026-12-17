"""Guest and Investor catalog search and published card read.

No bearer and no call to `charge`. Other product routes keep their own gates.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.agent.core.search import read_card, search_catalog

router = APIRouter()

_CARD = ("id", "address", "city", "price", "noi", "cap_rate", "size", "as_of")


def _public(row) -> dict:
    dumped = row.model_dump(mode="json")
    return {key: dumped[key] for key in _CARD}


@router.get("/search")
async def search(request: Request, q: str = ""):
    rows, selected = await search_catalog(
        request.app.state.listing_store,
        request.app.state.event_store,
        q,
        datetime.now(timezone.utc),
        getattr(request.app.state, "filter_llm", None),
    )
    return {"listings": [_public(row) for row in rows], "filters": selected}


@router.get("/listings/{listing_id}")
def listing_card(listing_id: str, request: Request):
    row = read_card(request.app.state.listing_store, listing_id)
    if row is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return _public(row)
