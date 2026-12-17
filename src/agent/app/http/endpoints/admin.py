"""Admin audit. Every job, every guardrail event, and one session from an event.

The event question was masked when it was written. That read does not mask
again and does not apply a phrase list. The transcript is masked on the way out.
There is no index of every session. An admin reads one user's sessions from that user.
"""

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.job_store import get, list_all
from src.agent.adapters.key_budget import clear_account, fill_account, read_browser, read_spent
from src.agent.adapters.rate_limit import clear, fill, peek
from src.agent.adapters.submission_allowance import read as read_allowance
from src.agent.adapters.submission_allowance import refresh as refresh_allowance
from src.agent.adapters.submission_allowance import revoke as revoke_allowance
from src.agent.app.http.utils.deps import admin_account, require_signed_admin
from src.agent.app.http.utils.listing_response import listing_json
from src.agent.app.job_runner import source_path, source_view
from src.agent.core.guardrail_events import read_events
from src.agent.core.listings import SUBMISSION_CAP, submissions_used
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
        # The admin column is the listing. A question title is only for a thread with no card.
        if listing is not None and listing.address.strip():
            name = listing.address.strip()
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


async def _limits(request: Request, user: User) -> dict:
    env = request.app.state.env
    redis = request.app.state.redis
    moment = datetime.now(timezone.utc)
    limit = int(env.get("API_RATE_LIMIT", "60"))
    window = int(env.get("API_RATE_WINDOW_SECONDS", "60"))
    rate = await peek(
        redis,
        user.key_hash,
        limit=limit,
        window_seconds=window,
        now=time.time(),
    )
    day = moment.date().isoformat()
    key_spent = await read_spent(redis, user.key_hash, day=day)
    browser_spent = await read_browser(redis, user.id, day=day)
    body = {
        "rate": {
            "limit": rate.limit,
            "remaining": rate.remaining,
            "window_seconds": rate.window_seconds,
        },
        "budget": {
            "spent_usd": key_spent + browser_spent,
            "key_usd": key_spent,
            "browser_usd": browser_spent,
            "cap_usd": float(env.get("API_KEY_BUDGET_USD", "10")),
        },
    }
    if user.role in ("Broker", "Admin"):
        since, blocked = await read_allowance(redis, user.id, now=moment)
        body["submissions"] = {
            "used": submissions_used(
                request.app.state.listing_store, user.id, moment, since=since
            ),
            "cap": SUBMISSION_CAP,
            "revoked": blocked,
        }
    return body


@router.get("/admin/users/{user_id}")
async def read_user(user_id: str, request: Request):
    account = admin_account(request)
    if isinstance(account, JSONResponse):
        return account
    user = request.app.state.user_store.by_id(user_id)
    if user is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    body = {
        **_account(user),
        "sessions": _sessions_for(request, user),
        "limits": await _limits(request, user),
    }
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
        store = request.app.state.listing_store
        body["listings"] = [
            listing_json(store, listing) for listing in store.for_broker(user.id)
        ]
    return body


class NewPassword(BaseModel):
    """The replacement password. The salt, hash, and key stay off the response."""

    model_config = ConfigDict(extra="forbid")

    password: str


_LIMITS = frozenset({"rate", "budget", "submissions"})
_ACTIONS = frozenset({"refresh", "revoke"})


@router.post("/admin/users/{user_id}/limits/{kind}/{action}")
async def set_user_limit(user_id: str, kind: str, action: str, request: Request):
    """Refresh gives the allowance back. Revoke uses it up until the window or UTC day ends."""
    account = admin_account(request)
    if isinstance(account, JSONResponse):
        return account
    if kind not in _LIMITS or action not in _ACTIONS:
        return JSONResponse({"error": "not found"}, status_code=404)
    user = request.app.state.user_store.by_id(user_id)
    if user is None or (kind == "submissions" and user.role not in ("Broker", "Admin")):
        return JSONResponse({"error": "not found"}, status_code=404)
    redis = request.app.state.redis
    env = request.app.state.env
    moment = datetime.now(timezone.utc)
    if kind == "rate":
        limit = int(env.get("API_RATE_LIMIT", "60"))
        window = int(env.get("API_RATE_WINDOW_SECONDS", "60"))
        now = time.time()
        if action == "refresh":
            await clear(redis, user.key_hash, window_seconds=window, now=now)
        else:
            await fill(redis, user.key_hash, limit=limit, window_seconds=window, now=now)
    elif kind == "budget":
        day = moment.date().isoformat()
        cap = float(env.get("API_KEY_BUDGET_USD", "10"))
        if action == "refresh":
            await clear_account(redis, user.key_hash, user.id, day=day)
        else:
            await fill_account(redis, user.key_hash, user.id, day=day, cap_usd=cap)
    elif action == "refresh":
        await refresh_allowance(redis, user.id, now=moment)
    else:
        await revoke_allowance(redis, user.id, now=moment)
    return Response(status_code=204)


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
            event = {"at": item.get("at"), "status": item["status"]}
            trace_id = item.get("trace_id")
            if isinstance(trace_id, str) and trace_id:
                event["trace_id"] = trace_id
            found.append(event)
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
    trace_id = row.get("trace_id")
    if isinstance(trace_id, str) and trace_id:
        detail["trace_id"] = trace_id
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
