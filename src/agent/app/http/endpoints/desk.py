"""Broker desk. Guest search and the published card stay on the search router."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.job_store import list_ingest
from src.agent.app.http.utils.deps import account_of, require_broker, require_signed_admin
from src.agent.core.engagement import engagement
from src.agent.core.guardrail_events import broker_events
from src.agent.core.listings import ListingFrozen, edit_card, open_owned, publish, unpublish

router = APIRouter()


class CardEdit(BaseModel):
    """The five card fields. Address, city, and source are rejected."""

    model_config = ConfigDict(extra="forbid")

    price: float | None = None
    noi: float | None = None
    cap_rate: float | None = None
    size: float | None = None
    as_of: str | None = None


def _dump(row) -> dict:
    return row.model_dump(mode="json")


def _missing() -> JSONResponse:
    return JSONResponse({"error": "not found"}, status_code=404)


async def _owner(request: Request):
    """The signed-in broker, or an admin publishing listings from their own ingest."""
    account = account_of(request)
    if account is not None and account.role == "Admin":
        return await require_signed_admin(request)
    return await require_broker(request)


@router.get("/desk/guardrails")
async def read_guardrails(request: Request):
    account = await require_broker(request)
    if isinstance(account, JSONResponse):
        return account
    return {
        "events": broker_events(
            request.app.state.event_store,
            request.app.state.listing_store,
            account.id,
        )
    }


@router.get("/desk/engagement")
async def read_engagement(request: Request):
    account = await require_broker(request)
    if isinstance(account, JSONResponse):
        return account
    state = request.app.state
    return {
        "listings": engagement(
            account.id,
            state.listing_store,
            state.watchlist_store,
            state.session_store,
            state.sent_store,
        )
    }


@router.get("/desk/jobs")
async def list_uploads(request: Request):
    account = await require_broker(request)
    if isinstance(account, JSONResponse):
        return account
    rows = await list_ingest(request.app.state.redis, account.id)
    return {
        "jobs": [
            {
                "id": row["id"],
                "kind": row["kind"],
                "created": row.get("created"),
                "finished": row.get("finished"),
            }
            for row in rows
        ]
    }


@router.get("/desk/listings")
async def list_listings(request: Request):
    account = await _owner(request)
    if isinstance(account, JSONResponse):
        return account
    rows = request.app.state.listing_store.for_broker(account.id)
    return {"listings": [_dump(row) for row in rows]}


@router.get("/desk/listings/{listing_id}")
async def open_listing(listing_id: str, request: Request):
    account = await _owner(request)
    if isinstance(account, JSONResponse):
        return account
    try:
        row = open_owned(request.app.state.listing_store, account.id, listing_id)
    except KeyError:
        return _missing()
    return _dump(row)


@router.get("/desk/listings/{listing_id}/sent")
async def read_sent(listing_id: str, request: Request):
    account = await _owner(request)
    if isinstance(account, JSONResponse):
        return account
    try:
        open_owned(request.app.state.listing_store, account.id, listing_id)
    except KeyError:
        return _missing()
    rows = request.app.state.sent_store.for_listing(listing_id)
    return {"sent": [row.model_dump(mode="json") for row in rows]}


@router.post("/desk/listings/{listing_id}")
async def edit_listing(listing_id: str, body: CardEdit, request: Request):
    account = await _owner(request)
    if isinstance(account, JSONResponse):
        return account
    store = request.app.state.listing_store
    try:
        open_owned(store, account.id, listing_id)
        updated = edit_card(store, listing_id, **body.model_dump(exclude_unset=True))
    except KeyError:
        return _missing()
    except ListingFrozen:
        return JSONResponse({"error": "published"}, status_code=409)
    except ValueError:
        return JSONResponse({"error": "card fields only"}, status_code=400)
    return _dump(updated)


@router.post("/desk/listings/{listing_id}/publish")
async def publish_listing(listing_id: str, request: Request):
    return await _flip(request, listing_id, publish)


@router.post("/desk/listings/{listing_id}/unpublish")
async def unpublish_listing(listing_id: str, request: Request):
    return await _flip(request, listing_id, unpublish)


async def _flip(request: Request, listing_id: str, change):
    account = await _owner(request)
    if isinstance(account, JSONResponse):
        return account
    store = request.app.state.listing_store
    try:
        open_owned(store, account.id, listing_id)
        updated = change(store, listing_id)
    except KeyError:
        return _missing()
    return _dump(updated)
