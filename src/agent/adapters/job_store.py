"""Redis job records. Public API: `create`, `get`, `update`.

Statuses are `pending`, `running`, `needs_confirm`, `done`, and `error`.
A process restart leaves `running` as `running`; nothing in this process resumes it.
"""

import json
import uuid
from typing import Any

_STATUSES = {"pending", "running", "needs_confirm", "done", "error"}
_TTL = 604800
_MISSING = object()


def _key(job_id: str) -> str:
    return f"job:{job_id}"


async def create(client, *, kind: str, total: int = 0, ttl: int = _TTL) -> dict[str, Any]:
    """A new `pending` job. `ttl` defaults to 7 days."""
    record = {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "status": "pending",
        "processed": 0,
        "total": total,
        "result": None,
        "error": None,
    }
    await client.set(_key(record["id"]), json.dumps(record), ex=ttl)
    return record


async def get(client, job_id: str) -> dict[str, Any] | None:
    """The stored record, or None when the id is unknown."""
    raw = await client.get(_key(job_id))
    if raw is None:
        return None
    return json.loads(raw)


async def update(
    client,
    job_id: str,
    *,
    status: str | None = None,
    processed: int | None = None,
    total: int | None = None,
    result: Any = _MISSING,
    error: Any = _MISSING,
) -> dict[str, Any]:
    """Change progress or status. The remaining TTL is kept."""
    record = await get(client, job_id)
    if record is None:
        raise KeyError(job_id)
    if status is not None:
        if status not in _STATUSES:
            raise ValueError(status)
        record["status"] = status
    if processed is not None:
        record["processed"] = processed
    if total is not None:
        record["total"] = total
    if result is not _MISSING:
        record["result"] = result
    if error is not _MISSING:
        record["error"] = error
    ttl = await client.ttl(_key(job_id))
    await client.set(_key(job_id), json.dumps(record), ex=ttl if ttl > 0 else _TTL)
    return record
