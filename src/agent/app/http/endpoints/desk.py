"""Broker desk. Guest search and the published card stay on the search router."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.job_store import list_all, list_ingest
from src.agent.app.http.utils.deps import account_of, require_broker, require_signed_admin
from src.agent.app.http.utils.listing_response import listing_json
from src.agent.core.engagement import engagement, listing_engagement
from src.agent.core.guardrail_events import broker_events
from src.agent.core.listings import (
    ListingFrozen,
    edit_card,
    open_owned,
    publish,
    remove_listing,
    unpublish,
)

router = APIRouter()


class CardEdit(BaseModel):
    """Card fields. Address, city, and source are rejected."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    deal_type: str | None = None
    property_type: str | None = None
    type_other: str | None = None
    total_price: float | None = None
    size_sqft: float | None = None
    condition: str | None = None
    region: str | None = None
    postal_code: str | None = None
    amenities: str | None = None
    seller: str | None = None
    price: float | None = None
    noi: float | None = None
    cap_rate: float | None = None
    size: float | None = None
    as_of: str | None = None


def _missing() -> JSONResponse:
    return JSONResponse({"error": "not found"}, status_code=404)


def _job_initiator(record: dict, users) -> str | None:
    """Username stored at submit, else the account still on file. None when neither exists."""
    stored = record.get("started_by_name")
    if isinstance(stored, str) and stored.strip():
        return stored.strip()
    account_id = record.get("started_by")
    if not isinstance(account_id, str) or not account_id.strip():
        return None
    user = users.by_id(account_id)
    if user is None or not str(user.username or "").strip():
        return None
    return user.username.strip()


def _ingest_for_listing(records: list[dict], listing) -> list[dict]:
    """Ingest jobs that created this listing or later upserted it. Newest first.

    A re-upload keeps the original source on the listing and names that listing
    in the job result. Same source id covers the job that first stored it.
    """
    listing_id = str(listing.id)
    source_id = str(listing.source_id)
    matched = []
    for record in records:
        if str(record.get("kind") or "") != "ingest":
            continue
        if str(record.get("source_id") or "") == source_id:
            matched.append(record)
            continue
        result = record.get("result")
        ids = result.get("listing_ids") if isinstance(result, dict) else None
        if isinstance(ids, list) and listing_id in {str(item) for item in ids}:
            matched.append(record)
    matched.sort(key=lambda row: str(row.get("created") or ""), reverse=True)
    return matched


async def _listing_jobs(request: Request, listing) -> list[dict]:
    records = await list_all(request.app.state.redis)
    users = request.app.state.user_store
    return [
        {
            "id": row["id"],
            "status": row.get("status"),
            "created": row.get("created"),
            "finished": row.get("finished"),
            "initiator": _job_initiator(row, users),
        }
        for row in _ingest_for_listing(records, listing)
    ]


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
    store = request.app.state.listing_store
    rows = store.for_broker(account.id)
    return {"listings": [listing_json(store, row) for row in rows]}


@router.get("/desk/listings/{listing_id}")
async def open_listing(listing_id: str, request: Request):
    account = await _owner(request)
    if isinstance(account, JSONResponse):
        return account
    store = request.app.state.listing_store
    try:
        row = open_owned(store, account.id, listing_id)
    except KeyError:
        return _missing()
    body = listing_json(store, row)
    body["jobs"] = await _listing_jobs(request, row)
    body["engagement"] = listing_engagement(
        row.id,
        request.app.state.watchlist_store,
        request.app.state.session_store,
        request.app.state.sent_store,
    )
    return body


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
    return listing_json(store, updated)


@router.post("/desk/listings/{listing_id}/publish")
async def publish_listing(listing_id: str, request: Request):
    return await _flip(request, listing_id, publish)


@router.post("/desk/listings/{listing_id}/unpublish")
async def unpublish_listing(listing_id: str, request: Request):
    return await _flip(request, listing_id, unpublish)


@router.delete("/desk/listings/{listing_id}")
async def drop_listing(listing_id: str, request: Request):
    account = await _owner(request)
    if isinstance(account, JSONResponse):
        return account
    store = request.app.state.listing_store
    try:
        remove_listing(
            store,
            account.id,
            listing_id,
            admin=account.role == "Admin",
        )
    except KeyError:
        return _missing()
    return {"listing_id": listing_id}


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
    return listing_json(store, updated)
