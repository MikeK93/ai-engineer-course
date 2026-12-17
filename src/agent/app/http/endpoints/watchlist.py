"""Investor watchlist. Guest, Broker, and Admin are rejected."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from src.agent.app.http.utils.deps import _admit, investor_account

router = APIRouter()


class SaveWatch(BaseModel):
    """The listing to save. The investor id comes from the signed-in account."""

    model_config = ConfigDict(extra="forbid")

    listing_id: str


@router.post("/watchlist")
async def save_watch(body: SaveWatch, request: Request):
    account = investor_account(request)
    if account is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    request.app.state.watchlist_store.save(account.id, body.listing_id)
    return {"listing_id": body.listing_id}


@router.delete("/watchlist/{listing_id}")
async def remove_watch(listing_id: str, request: Request):
    account = investor_account(request)
    if account is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    request.app.state.watchlist_store.remove(account.id, listing_id)
    return {"listing_id": listing_id}


@router.get("/watchlist")
async def read_watch(request: Request):
    account = investor_account(request)
    if account is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    rows = request.app.state.watchlist_store.for_investor(account.id)
    return {"listing_ids": [row.listing_id for row in rows]}
