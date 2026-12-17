"""Redis job records. Public API: `create`, `get`, `update`, `queue_depth`, `list_for`, `list_ingest`, `list_all`, `investor_kind`.

Statuses are `pending`, `running`, `needs_confirm`, `needs_ocr`, `done`, and `error`.
A process restart leaves `running` as `running`; nothing in this process resumes it.
"""

import json
import uuid
from datetime import datetime, timezone
from typing import Any

_STATUSES = {"pending", "running", "needs_confirm", "needs_ocr", "done", "error"}
_INVESTOR_KINDS = {"listing-batch", "shortlist-compare"}
_TTL = 604800
_MISSING = object()
_TERMINAL = {"done", "error"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _key(job_id: str) -> str:
    return f"job:{job_id}"


def investor_kind(kind: str) -> bool:
    """True for the two jobs an Investor can start. Ingest is not one of them."""
    return kind in _INVESTOR_KINDS


async def create(
    client,
    *,
    kind: str,
    total: int = 0,
    questions: list[str] | None = None,
    ttl: int = _TTL,
    started_by: str | None = None,
    source_id: str | None = None,
    upload: str | None = None,
    ingest_job_id: str | None = None,
    source: dict | None = None,
) -> dict[str, Any]:
    """A new `pending` job. `ttl` defaults to 7 days. `started_by` is the account id.

    `created` is the UTC time this record was written. `finished` stays empty until the job ends.
    `source` is the document kind and locator, kept when the source row is removed.
    """
    record = {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "status": "pending",
        "created": _now(),
        "finished": None,
        "processed": 0,
        "total": total,
        "result": None,
        "error": None,
        "questions": list(questions or []),
        "checkpoint": None,
        "decision": None,
        "effect_started": False,
        "pending_tool": None,
        "started_by": started_by,
        "source_id": source_id,
        "upload": upload,
        "ingest_job_id": ingest_job_id,
        "source": source,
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


async def list_all(client) -> list[dict[str, Any]]:
    """Every stored job. Investor jobs and ingest jobs share this list.

    shortcut: SCAN of job:* on each read, switch to an index when the keyspace is large.
    """
    found: list[dict[str, Any]] = []
    async for key in client.scan_iter(match="job:*"):
        raw = await client.get(key)
        if raw is None:
            continue
        record = json.loads(raw)
        if isinstance(record, dict):
            found.append(record)
    return found


async def _owned(client, account_id: str, kinds: set[str]) -> list[dict[str, Any]]:
    """Jobs this account started whose kind is in `kinds`."""
    return [
        record
        for record in await list_all(client)
        if record.get("started_by") == account_id and str(record.get("kind") or "") in kinds
    ]


async def list_for(client, account_id: str) -> list[dict[str, Any]]:
    """Jobs this account started. Ingest and other kinds stay off the list."""
    return await _owned(client, account_id, _INVESTOR_KINDS)


async def list_ingest(client, account_id: str) -> list[dict[str, Any]]:
    """Ingest jobs this account started. Listing-batch and shortlist-compare stay off."""
    return await _owned(client, account_id, {"ingest"})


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
    source: Any = _MISSING,
) -> dict[str, Any]:
    """Change progress or status. The remaining TTL is kept.

    `finished` is stamped when status first becomes `done` or `error`, and cleared otherwise.
    """
    record = await get(client, job_id)
    if record is None:
        raise KeyError(job_id)
    if status is not None:
        if status not in _STATUSES:
            raise ValueError(status)
        previous = record.get("status")
        record["status"] = status
        if status in _TERMINAL:
            if previous not in _TERMINAL:
                record["finished"] = _now()
        else:
            record["finished"] = None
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
    if source is not _MISSING:
        record["source"] = source
    ttl = await client.ttl(_key(job_id))
    await client.set(_key(job_id), json.dumps(record), ex=ttl if ttl > 0 else _TTL)
    return record
