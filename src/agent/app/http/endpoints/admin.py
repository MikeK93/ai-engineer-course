"""Admin audit. Every job, every guardrail event, and one session from an event.

The event question was masked when it was written. That read does not mask
again and does not apply a phrase list. The transcript is masked on the way out.
There is no index of every session. An admin reads one user's sessions from that user.
"""

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.job_store import get, list_all
from src.agent.app.http.utils.deps import require_signed_admin
from src.agent.app.job_runner import source_path, source_view
from src.agent.core.guardrail_events import read_events
from src.agent.core.passwords import hash_password
from src.agent.core.pii_mask import mask_pii
from src.agent.domain.user import User

router = APIRouter()


def _account(user: User) -> dict:
    return {"id": user.id, "username": user.username, "role": user.role}


def _sessions_for(request: Request, user: User) -> list[dict]:
    rows = []
    store = request.app.state.session_store
    ask_id = store.ask_session(user.key_hash)
    for session_id, listing_id, pending, _activity_at, display_name in store.list_owned(
        user.key_hash
    ):
        name = store.resolved_name(session_id, display_name)
        listing = None if listing_id is None else request.app.state.listing_store.listing(listing_id)
        rows.append(
            {
                "session_id": session_id,
                "listing_id": listing_id,
                "name": name,
                "waiting": bool(pending),
            }
        )
    return rows


@router.get("/admin/users")
async def list_users(request: Request):
    account = await require_signed_admin(request)
    if isinstance(account, JSONResponse):
        return account
    return {"users": [_account(user) for user in request.app.state.user_store.all()]}


@router.get("/admin/users/{user_id}")
async def read_user(user_id: str, request: Request):
    account = await require_signed_admin(request)
    if isinstance(account, JSONResponse):
        return account
    user = request.app.state.user_store.by_id(user_id)
    if user is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    body = {**_account(user), "sessions": _sessions_for(request, user)}
    if user.role == "Investor":
        saved = []
        for watch in request.app.state.watchlist_store.for_investor(user.id):
            listing = request.app.state.listing_store.listing(watch.listing_id)
            saved.append(
                {
                    "listing_id": watch.listing_id,
                    "address": "" if listing is None else listing.address,
                    "city": "" if listing is None else listing.city,
                }
            )
        body["saved"] = saved
    elif user.role == "Broker":
        body["listings"] = [
            {
                "id": listing.id,
                "address": listing.address,
                "city": listing.city,
                "published": listing.published,
            }
            for listing in request.app.state.listing_store.for_broker(user.id)
        ]
    return body


class NewPassword(BaseModel):
    """The replacement password. The salt, hash, and key stay off the response."""

    model_config = ConfigDict(extra="forbid")

    password: str


@router.post("/admin/users/{user_id}/password")
async def reset_user_password(user_id: str, body: NewPassword, request: Request):
    account = await require_signed_admin(request)
    if isinstance(account, JSONResponse):
        return account
    if body.password == "":
        return JSONResponse({"error": "password required"}, status_code=400)
    salt, digest = hash_password(body.password)
    if not request.app.state.user_store.set_password(user_id, salt, digest):
        return JSONResponse({"error": "not found"}, status_code=404)
    return Response(status_code=204)


@router.get("/admin/users/{user_id}/sessions/{session_id}")
async def read_user_session(user_id: str, session_id: str, request: Request):
    account = await require_signed_admin(request)
    if isinstance(account, JSONResponse):
        return account
    user = request.app.state.user_store.by_id(user_id)
    if user is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    turns = request.app.state.session_store.load(session_id, owner=user.key_hash)
    if turns is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {
        "messages": [
            {"role": role, "content": mask_pii(content)}
            for role, content, _created_at in turns
        ]
    }


def _job_summary(row: dict) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "status": row.get("status"),
        "created": row.get("created"),
        "finished": row.get("finished"),
    }


def _stored_source(request: Request, row: dict):
    source_id = row.get("source_id")
    if not source_id:
        return None
    return request.app.state.listing_store.source(str(source_id))


def _job_source(request: Request, row: dict) -> dict | None:
    return source_view(row, _stored_source(request, row))


def _events(row: dict) -> list[dict]:
    """Status hops only. Question text and upload bodies stay off this list."""
    found = []
    for item in row.get("events") or []:
        if isinstance(item, dict) and item.get("status"):
            found.append({"at": item.get("at"), "status": item["status"]})
    return found


def _job_detail(request: Request, row: dict) -> dict:
    detail = {
        **_job_summary(row),
        "error": row.get("error"),
        "result": row.get("result"),
        "pending_tool": row.get("pending_tool"),
        "events": _events(row),
    }
    source = _job_source(request, row)
    if source is not None:
        detail["source"] = source
    return detail


@router.get("/admin/jobs")
async def list_every_job(request: Request):
    account = await require_signed_admin(request)
    if isinstance(account, JSONResponse):
        return account
    rows = await list_all(request.app.state.redis)
    return {"jobs": [_job_summary(row) for row in rows]}


@router.get("/admin/jobs/{job_id}")
async def read_one_job(job_id: str, request: Request):
    account = await require_signed_admin(request)
    if isinstance(account, JSONResponse):
        return account
    record = await get(request.app.state.redis, job_id)
    if record is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return _job_detail(request, record)


@router.get("/admin/jobs/{job_id}/source")
async def read_job_source(job_id: str, request: Request):
    """The file ingest stored, so an admin can open the original upload."""
    account = await require_signed_admin(request)
    if isinstance(account, JSONResponse):
        return account
    record = await get(request.app.state.redis, job_id)
    if record is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    found = source_path(record, _stored_source(request, record))
    if found is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    filename, path = found
    media = "application/pdf" if path.suffix == ".pdf" else "text/html; charset=utf-8"
    return FileResponse(
        path,
        media_type=media,
        filename=filename,
        content_disposition_type="inline",
    )


@router.get("/admin/guardrails")
async def read_every_event(request: Request):
    account = await require_signed_admin(request)
    if isinstance(account, JSONResponse):
        return account
    events = read_events(request.app.state.event_store, account.role)
    return {"events": [event.model_dump(mode="json") for event in events]}


@router.get("/admin/sessions/{session_id}")
async def open_event_session(session_id: str, request: Request):
    account = await require_signed_admin(request)
    if isinstance(account, JSONResponse):
        return account
    events = read_events(request.app.state.event_store, account.role)
    if not any(event.session_id == session_id for event in events):
        return JSONResponse({"error": "not found"}, status_code=404)
    turns = request.app.state.session_store.load(session_id)
    if turns is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {
        "messages": [
            {"role": role, "content": mask_pii(content)}
            for role, content, _created_at in turns
        ]
    }
