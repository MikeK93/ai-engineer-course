"""Redis job records. Public API: `create`, `get`, `update`, `delete`, `queue_depth`, `summary`, `list_for`, `list_ingest`, `list_all`, `investor_kind`.

Statuses are `pending`, `running`, `needs_confirm`, `needs_ocr`, `done`, and `error`.
A process restart leaves `running` as `running`; nothing in this process resumes it.
A status change appends `{at, status}` to `events` and logs `job <id> <from> -> <to>`.
"""

import json
import logging
import math
import uuid
from datetime import datetime, timezone
from typing import Any

_log = logging.getLogger("job")

_STATUSES = {"pending", "running", "needs_confirm", "needs_ocr", "done", "error"}
_INVESTOR_KINDS = {"listing-batch", "shortlist-compare"}
_TTL = 604800
_MISSING = object()
_TERMINAL = {"done", "error"}
_EVENT_CAP = 32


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
    started_by_name: str | None = None,
    source_id: str | None = None,
    upload: str | None = None,
    ingest_job_id: str | None = None,
    source: dict | None = None,
) -> dict[str, Any]:
    """A new `pending` job. `ttl` defaults to 7 days.

    `started_by` is the account id. `started_by_name` is that account's username at
    submit time. Both stay empty when the submitter was not recorded.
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
        "started_by_name": started_by_name,
        "source_id": source_id,
        "upload": upload,
        "ingest_job_id": ingest_job_id,
        "source": source,
    }
    await client.set(_key(record["id"]), json.dumps(record), ex=ttl)
    return record


def _remember(
    record: dict[str, Any], at: str, status: str, trace_id: str | None = None
) -> None:
    """shortcut: last 32 status changes; raise the cap if one job hops more than that."""
    prior = record.get("events")
    events = list(prior) if isinstance(prior, list) else []
    event: dict[str, Any] = {"at": at, "status": status}
    if trace_id:
        event["trace_id"] = trace_id
    events.append(event)
    record["events"] = events[-_EVENT_CAP:]


def _duration_ms(record: dict[str, Any]) -> float | None:
    created = record.get("created")
    finished = record.get("finished")
    if not isinstance(created, str) or not isinstance(finished, str):
        return None
    try:
        start = datetime.fromisoformat(created)
        end = datetime.fromisoformat(finished)
    except ValueError:
        return None
    return max(0.0, (end - start).total_seconds() * 1000)


def _p50(samples: list[float]) -> float | None:
    """Nearest-rank p50, same rule as the gateway latency snapshot."""
    if not samples:
        return None
    ordered = sorted(samples)
    rank = math.ceil(0.5 * len(ordered))
    return float(ordered[min(len(ordered), max(rank, 1)) - 1])


async def summary(client) -> dict[str, Any]:
    """Counts by status, plus p50 of created-to-finished for `done` and `error`.

    shortcut: SCAN of job:* on each read, same as queue_depth.
    """
    counts = {status: 0 for status in _STATUSES}
    samples: list[float] = []
    async for key in client.scan_iter(match="job:*"):
        raw = await client.get(key)
        if raw is None:
            continue
        record = json.loads(raw)
        if not isinstance(record, dict):
            continue
        status = record.get("status")
        if status not in _STATUSES:
            continue
        counts[status] += 1
        if status in _TERMINAL:
            duration = _duration_ms(record)
            if duration is not None:
                samples.append(duration)
    return {**counts, "duration_ms_p50": _p50(samples)}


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


async def delete(client, job_id: str) -> bool:
    """Remove the job record. False when that id is not stored.

    The corpus document and any listing stay. This only drops the desk record.
    """
    removed = await client.delete(_key(job_id))
    if not removed:
        return False
    _log.info("job %s dropped", job_id)
    return True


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
    A changed status appends one event. Setting the same status again does not.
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
        if status != previous:
            at = record["finished"] if status in _TERMINAL and previous not in _TERMINAL else _now()
            run_trace = uuid.uuid4().hex if status == "running" else None
            if run_trace:
                record["trace_id"] = run_trace
                _log.info("job %s trace_id=%s", job_id, run_trace)
            _remember(record, at, status, run_trace)
            _log.info("job %s %s -> %s", job_id, previous, status)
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
