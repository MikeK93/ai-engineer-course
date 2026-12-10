"""POST, GET, and DELETE /api-keys."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.agent.adapters.api_keys import create_key, forget, list_key_ids, revoke_key
from src.agent.app.http.utils.deps import _admit

router = APIRouter()


@router.post("/api-keys")
async def add_api_key(request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    key_id, raw = await create_key(request.app.state.redis, admitted.digest)
    store = getattr(request.app.state, "key_store", None)
    if store is not None:
        store.add(key_id, admitted.digest)
    return {"id": key_id, "key": raw}


@router.get("/api-keys")
async def read_api_keys(request: Request):
    admitted = await _admit(request)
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


@router.delete("/api-keys/{key_id}")
async def remove_api_key(key_id: str, request: Request):
    admitted = await _admit(request)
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
