"""Redis job records. Public API: `create`, `get`, `update`, `queue_depth`.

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


async def create(
    client,
    *,
    kind: str,
    total: int = 0,
    questions: list[str] | None = None,
    ttl: int = _TTL,
) -> dict[str, Any]:
    """A new `pending` job. `ttl` defaults to 7 days."""
    record = {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "status": "pending",
        "processed": 0,
        "total": total,
        "result": None,
        "error": None,
        "questions": list(questions or []),
        "checkpoint": None,
        "decision": None,
        "effect_started": False,
        "pending_tool": None,
    }
    await client.set(_key(record["id"]), json.dumps(record), ex=ttl)
    return record


async def queue_depth(client) -> int:
    """Jobs waiting or in progress. `pending` plus `running` only.

    shortcut: SCAN of job:* on each read, switch to a counter when the keyspace is large.
    """
    depth = 0
    async for key in client.scan_iter(match="job:*"):
        raw = await client.get(key)
        if raw is None:
            continue
        record = json.loads(raw)
        if isinstance(record, dict) and record.get("status") in {"pending", "running"}:
            depth += 1
    return depth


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
    checkpoint: Any = _MISSING,
    decision: Any = _MISSING,
    effect_started: bool | object = _MISSING,
    pending_tool: Any = _MISSING,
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
    if checkpoint is not _MISSING:
        record["checkpoint"] = checkpoint
    if decision is not _MISSING:
        record["decision"] = decision
    if effect_started is not _MISSING:
        record["effect_started"] = bool(effect_started)
    if pending_tool is not _MISSING:
        record["pending_tool"] = pending_tool
    ttl = await client.ttl(_key(job_id))
    await client.set(_key(job_id), json.dumps(record), ex=ttl if ttl > 0 else _TTL)
    return record
