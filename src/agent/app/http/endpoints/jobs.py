"""Job routes. Listing batch and shortlist compare share one runner."""

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.job_store import create, delete, get, investor_kind, list_for, update
from src.agent.app.http.utils.deps import _admit, account_of, investor_account
from src.agent.app.job_runner import project_job, source_path

router = APIRouter()


class ListingBatch(BaseModel):
    """Several independent questions. One job runs them in order."""

    model_config = ConfigDict(extra="forbid")

    questions: list[str]


class ShortlistProperty(BaseModel):
    """One property in a shortlist compare."""

    model_config = ConfigDict(extra="forbid")

    name: str
    rent: float | None = None
    area: float | None = None


class ShortlistCompare(BaseModel):
    """CRE shortlist. The listing-batch runner handles one property at a time."""

    model_config = ConfigDict(extra="forbid")

    properties: list[ShortlistProperty]


def _property_question(item: ShortlistProperty) -> str:
    return (
        f"Compare {item.name} (rent {item.rent}, area {item.area}). "
        "Report NOI, cap rate, cash-on-cash, equity multiple, and IRR."
    )


class JobConfirm(BaseModel):
    """Allow or refuse the paused side effect."""

    model_config = ConfigDict(extra="forbid")

    allow: bool


async def _start(request: Request, *, kind: str, questions: list[str]):
    account = investor_account(request)
    if account is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    ttl = int(request.app.state.env.get("JOB_RECORD_TTL_SECONDS", "604800"))
    job = await create(
        redis,
        kind=kind,
        total=len(questions),
        questions=questions,
        ttl=ttl,
        started_by=account.id,
    )
    await request.app.state.job_queue.enqueue_run(job["id"])
    return {"job_id": job["id"]}


@router.post("/jobs/listing-batch", status_code=202)
async def listing_batch(body: ListingBatch, request: Request):
    return await _start(request, kind="listing-batch", questions=list(body.questions))


@router.post("/jobs/shortlist-compare", status_code=202)
async def shortlist_compare(body: ShortlistCompare, request: Request):
    questions = [_property_question(item) for item in body.properties]
    return await _start(request, kind="shortlist-compare", questions=questions)


@router.get("/jobs")
async def list_jobs(request: Request):
    account = investor_account(request)
    if account is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    rows = await list_for(request.app.state.redis, account.id)
    return {"jobs": [{"id": row["id"], "kind": row["kind"]} for row in rows]}


@router.post("/jobs/{job_id}/ocr", status_code=202)
async def start_ocr(job_id: str, request: Request):
    """Enqueue OCR for an ingest job that stopped because the PDF has no text layer."""
    account = account_of(request)
    if account is None or account.role not in {"Broker", "Admin"}:
        return JSONResponse({"error": "broker required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    record = await get(redis, job_id)
    if (
        record is None
        or record.get("kind") != "ingest"
        or record.get("status") != "needs_ocr"
        or not record.get("source_id")
        or (account.role != "Admin" and record.get("started_by") != account.id)
    ):
        return JSONResponse({"error": "ocr not required"}, status_code=404)
    ttl = int(request.app.state.env.get("JOB_RECORD_TTL_SECONDS", "604800"))
    job = await create(
        redis,
        kind="ocr",
        total=1,
        ttl=ttl,
        started_by=account.id,
        source_id=str(record["source_id"]),
        ingest_job_id=job_id,
    )
    await request.app.state.job_queue.enqueue_run(job["id"])
    return {"job_id": job["id"], "source_id": record["source_id"]}


@router.get("/jobs/{job_id}")
async def read_job(job_id: str, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    record = await get(request.app.state.redis, job_id)
    if record is None:
        return JSONResponse({"error": "unknown job"}, status_code=404)
    return project_job(record, _source_row(request, record))


def _source_row(request: Request, record: dict):
    source_id = record.get("source_id")
    if not source_id:
        return None
    return request.app.state.listing_store.source(str(source_id))


@router.get("/jobs/{job_id}/source")
async def read_job_source(job_id: str, request: Request):
    """The file this ingest stored, so the broker can open the original upload."""
    account = account_of(request)
    if account is None or account.role not in {"Broker", "Admin"}:
        return JSONResponse({"error": "broker required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    record = await get(request.app.state.redis, job_id)
    if record is None or (
        account.role != "Admin" and record.get("started_by") != account.id
    ):
        return JSONResponse({"error": "not found"}, status_code=404)
    found = source_path(record, _source_row(request, record))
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


@router.post("/jobs/{job_id}/confirm", status_code=202)
async def confirm_job(job_id: str, body: JobConfirm, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    record = await get(redis, job_id)
    if (
        record is None
        or not investor_kind(str(record.get("kind") or ""))
        or record.get("status") != "needs_confirm"
        or not record.get("checkpoint")
    ):
        return JSONResponse({"error": "no paused job"}, status_code=404)
    await update(redis, job_id, decision="allow" if body.allow else "deny")
    await request.app.state.job_queue.enqueue_resume(job_id)
    updated = await get(redis, job_id)
    return project_job(updated or record)


@router.delete("/jobs/{job_id}", status_code=204)
async def drop_job(job_id: str, request: Request):
    """Remove one job record. The corpus document and any listing stay."""
    account = account_of(request)
    if account is None or account.role not in {"Broker", "Admin"}:
        return JSONResponse({"error": "broker required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    record = await get(redis, job_id)
    if record is None:
        return JSONResponse({"error": "unknown job"}, status_code=404)
    if account.role != "Admin" and record.get("started_by") != account.id:
        return JSONResponse({"error": "not your job"}, status_code=403)
    if not await delete(redis, job_id):
        return JSONResponse({"error": "unknown job"}, status_code=404)
    return Response(status_code=204)


@router.post("/jobs/{job_id}/retry", status_code=202)
async def retry_job(job_id: str, request: Request):
    """Run a failed job again. A side effect that already started stays stopped."""
    account = account_of(request)
    if account is None:
        return JSONResponse({"error": "sign in required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    record = await get(redis, job_id)
    if record is None or (
        account.role != "Admin" and record.get("started_by") != account.id
    ):
        return JSONResponse({"error": "not found"}, status_code=404)
    if record.get("status") != "error":
        return JSONResponse({"error": "not failed"}, status_code=409)
    if record.get("effect_started"):
        return JSONResponse({"error": "side effect already started"}, status_code=409)
    await update(redis, job_id, status="pending", error=None)
    await request.app.state.job_queue.enqueue_run(job_id)
    fresh = await get(redis, job_id)
    return project_job(fresh or record, _source_row(request, fresh or record))
