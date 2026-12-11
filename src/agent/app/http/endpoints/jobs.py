"""Job routes. Listing batch and shortlist compare share one runner."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.job_store import create, get, update
from src.agent.app.http.utils.deps import _admit
from src.agent.app.job_runner import project_job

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


@router.post("/jobs/listing-batch", status_code=202)
async def listing_batch(body: ListingBatch, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    ttl = int(request.app.state.env.get("JOB_RECORD_TTL_SECONDS", "604800"))
    job = await create(
        redis,
        kind="listing-batch",
        total=len(body.questions),
        questions=list(body.questions),
        ttl=ttl,
    )
    await request.app.state.job_queue.enqueue_run(job["id"])
    return {"job_id": job["id"]}


@router.post("/jobs/shortlist-compare", status_code=202)
async def shortlist_compare(body: ShortlistCompare, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    questions = [_property_question(item) for item in body.properties]
    ttl = int(request.app.state.env.get("JOB_RECORD_TTL_SECONDS", "604800"))
    job = await create(
        redis,
        kind="shortlist-compare",
        total=len(questions),
        questions=questions,
        ttl=ttl,
    )
    await request.app.state.job_queue.enqueue_run(job["id"])
    return {"job_id": job["id"]}


@router.get("/jobs/{job_id}")
async def read_job(job_id: str, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    record = await get(request.app.state.redis, job_id)
    if record is None:
        return JSONResponse({"error": "unknown job"}, status_code=404)
    return project_job(record)


@router.post("/jobs/{job_id}/confirm", status_code=202)
async def confirm_job(job_id: str, body: JobConfirm, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    record = await get(redis, job_id)
    if record is None or record.get("status") != "needs_confirm" or not record.get("checkpoint"):
        return JSONResponse({"error": "no paused job"}, status_code=404)
    await update(redis, job_id, decision="allow" if body.allow else "deny")
    await request.app.state.job_queue.enqueue_resume(job_id)
    updated = await get(redis, job_id)
    return project_job(updated or record)
