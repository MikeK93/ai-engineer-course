"""Broker or admin source submission. The handler does not fetch or extract."""

from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.job_store import create
from src.agent.app.http.utils.deps import account_of, require_broker, require_signed_admin
from src.agent.core.listings import accept_submission

router = APIRouter()


async def _submitter(request: Request):
    """The signed-in broker, or an admin submitting as their own account."""
    account = account_of(request)
    if account is not None and account.role == "Admin":
        return await require_signed_admin(request)
    return await require_broker(request)


class Submission(BaseModel):
    """A file (`filename` and `body`) or one HTML link (`url`)."""

    model_config = ConfigDict(extra="forbid")

    url: str | None = None
    filename: str | None = None
    body: str | None = None


@router.post("/sources", status_code=202)
async def submit_source(body: Submission, request: Request):
    account = await _submitter(request)
    if isinstance(account, JSONResponse):
        return account
    link = (body.url or "").strip()
    filename = (body.filename or "").strip()
    if bool(link) == bool(filename) or (filename and body.body is None):
        return JSONResponse({"error": "file or link"}, status_code=400)
    if link:
        kind, locator, upload = "link", link, None
    else:
        kind, locator, upload = "file", filename, body.body or ""
    source = accept_submission(
        request.app.state.listing_store,
        broker_id=account.id,
        kind=kind,
        locator=locator,
        now=datetime.now(timezone.utc),
    )
    if source is None:
        return JSONResponse({"error": "submission cap"}, status_code=429)
    # shortcut: file text rides on the job record, move it off Redis when uploads are large
    ttl = int(request.app.state.env.get("JOB_RECORD_TTL_SECONDS", "604800"))
    job = await create(
        request.app.state.redis,
        kind="ingest",
        total=1,
        ttl=ttl,
        started_by=account.id,
        source_id=source.id,
        upload=upload,
        source={"kind": kind, "locator": locator},
    )
    await request.app.state.job_queue.enqueue_run(job["id"])
    return {"job_id": job["id"], "source_id": source.id}


@router.get("/sources")
async def list_sources(request: Request):
    account = await _submitter(request)
    if isinstance(account, JSONResponse):
        return account
    store = request.app.state.listing_store
    rows = store.sources_for(account.id)
    counts: dict[str, int] = {}
    for listing in store.for_broker(account.id):
        counts[listing.source_id] = counts.get(listing.source_id, 0) + 1
    return {
        "sources": [
            {**row.model_dump(mode="json"), "listing_count": counts.get(row.id, 0)}
            for row in rows
        ]
    }


@router.delete("/sources/{source_id}")
async def remove_source(source_id: str, request: Request):
    account = await _submitter(request)
    if isinstance(account, JSONResponse):
        return account
    store = request.app.state.listing_store
    source = store.source(source_id)
    if source is None or source.broker_id != account.id:
        return JSONResponse({"error": "not found"}, status_code=404)
    store.delete_source(source_id)
    return {"source_id": source_id}
