"""POST, GET, and DELETE /api-keys. Writes need the seeded admin key.

`GET /api-keys/me` is any valid bearer. `GET /api-keys/{key_id}` is admin.
`/me` is registered before `/{key_id}` so that path is not a key id.
"""

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.agent.adapters.api_keys import create_key, forget, has_key, list_key_ids, revoke_key
from src.agent.adapters.key_budget import read_spent
from src.agent.adapters.rate_limit import peek
from src.agent.app.http.utils.deps import require_admin, require_bearer, role_of

router = APIRouter()


@router.post("/api-keys")
async def add_api_key(request: Request):
    admitted = await require_admin(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    key_id, raw = await create_key(request.app.state.redis, admitted.digest)
    store = getattr(request.app.state, "key_store", None)
    if store is not None:
        store.add(key_id, admitted.digest)
    return {"id": key_id, "key": raw}


@router.get("/api-keys")
async def read_api_keys(request: Request):
    admitted = await require_admin(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    store = getattr(request.app.state, "key_store", None)
    if store is not None:
        ids = sorted(
            digest for digest, owner in store.rows() if owner == admitted.digest
        )
    else:
        ids = await list_key_ids(request.app.state.redis, admitted.digest)
    return {"keys": [{"id": key_id} for key_id in ids]}


async def _detail(request: Request, digest: str) -> dict:
    env = request.app.state.env
    limit = int(env.get("API_RATE_LIMIT", "60"))
    window_seconds = int(env.get("API_RATE_WINDOW_SECONDS", "60"))
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    redis = request.app.state.redis
    spent = await read_spent(redis, digest, day=day)
    rate = await peek(
        redis,
        digest,
        limit=limit,
        window_seconds=window_seconds,
        now=time.time(),
    )
    return {
        "id": digest,
        "role": role_of(request, digest),
        "spent_usd": spent,
        "cap_usd": cap,
        "limit": rate.limit,
        "remaining": rate.remaining,
        "window_seconds": rate.window_seconds,
    }


@router.get("/api-keys/me")
async def read_my_api_key(request: Request):
    digest = await require_bearer(request)
    if isinstance(digest, JSONResponse):
        return digest
    return await _detail(request, digest)


@router.get("/api-keys/{key_id}")
async def read_api_key(key_id: str, request: Request):
    admitted = await require_admin(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    store = getattr(request.app.state, "key_store", None)
    if not await has_key(request.app.state.redis, key_id, store):
        return JSONResponse({"error": "unknown api key"}, status_code=404)
    return await _detail(request, key_id)


@router.delete("/api-keys/{key_id}")
async def remove_api_key(key_id: str, request: Request):
    admitted = await require_admin(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    store = getattr(request.app.state, "key_store", None)
    if store is not None:
        if store.owner(key_id) != admitted.digest:
            return JSONResponse({"error": "unknown api key"}, status_code=404)
        store.remove(key_id)
        await forget(request.app.state.redis, key_id)
        return {"id": key_id}
    if not await revoke_key(request.app.state.redis, key_id, admitted.digest):
        return JSONResponse({"error": "unknown api key"}, status_code=404)
    return {"id": key_id}
