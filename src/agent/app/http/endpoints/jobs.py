"""Job routes. Listing batch and shortlist compare share one runner."""

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.job_store import create, get, update
from src.agent.app.http.utils.deps import _admit, _agent, _guard_question, get_llm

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


async def _run_questions(redis, env, llm, mcp, job_id: str, questions: list[str], sessions: dict) -> None:
    """Run each question. A confirm pause is stored; one failure does not abort the rest."""
    await update(redis, job_id, status="running")
    results: list[dict] = []
    for index, question in enumerate(questions, start=1):
        try:
            agent = _agent(llm, env, mcp)
            trace = await agent.arun(_guard_question(question))
        except Exception as exc:
            results.append({"error": str(exc)})
            await update(redis, job_id, processed=index)
            continue
        if trace.stop == "confirm":
            sessions[job_id] = agent
            await update(redis, job_id, status="needs_confirm", processed=index, result=results)
            return
        if trace.stop == "answer":
            item = {"answer": trace.answer, "stop": trace.stop}
        else:
            item = {"error": trace.stop, "stop": trace.stop}
        results.append(item)
        await update(redis, job_id, processed=index)
    await update(redis, job_id, status="done", result=results)


class JobConfirm(BaseModel):
    """Allow or refuse the paused side effect."""

    model_config = ConfigDict(extra="forbid")

    allow: bool


def _trace_item(trace) -> dict:
    item = {"stop": trace.stop, "answer": trace.answer}
    if trace.tool_calls:
        item["tool_status"] = trace.tool_calls[-1].status
    return item


@router.post("/jobs/listing-batch", status_code=202)
async def listing_batch(
    body: ListingBatch,
    request: Request,
    background: BackgroundTasks,
    llm=Depends(get_llm),
):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    ttl = int(request.app.state.env.get("JOB_RECORD_TTL_SECONDS", "604800"))
    job = await create(redis, kind="listing-batch", total=len(body.questions), ttl=ttl)
    background.add_task(
        _run_questions,
        redis,
        request.app.state.env,
        llm,
        request.app.state.mcp,
        job["id"],
        list(body.questions),
        request.app.state.sessions,
    )
    return {"job_id": job["id"]}


@router.post("/jobs/shortlist-compare", status_code=202)
async def shortlist_compare(
    body: ShortlistCompare,
    request: Request,
    background: BackgroundTasks,
    llm=Depends(get_llm),
):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    redis = request.app.state.redis
    questions = [_property_question(item) for item in body.properties]
    ttl = int(request.app.state.env.get("JOB_RECORD_TTL_SECONDS", "604800"))
    job = await create(redis, kind="shortlist-compare", total=len(questions), ttl=ttl)
    background.add_task(
        _run_questions,
        redis,
        request.app.state.env,
        llm,
        request.app.state.mcp,
        job["id"],
        questions,
        request.app.state.sessions,
    )
    return {"job_id": job["id"]}


@router.get("/jobs/{job_id}")
async def read_job(job_id: str, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    record = await get(request.app.state.redis, job_id)
    if record is None:
        return JSONResponse({"error": "unknown job"}, status_code=404)
    return record


@router.post("/jobs/{job_id}/confirm")
async def confirm_job(job_id: str, body: JobConfirm, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    agent = request.app.state.sessions.pop(job_id, None)
    if agent is None:
        return JSONResponse({"error": "no paused job"}, status_code=404)
    trace = await agent.aresume(body.allow)
    record = await get(request.app.state.redis, job_id)
    results = list((record or {}).get("result") or [])
    results.append(_trace_item(trace))
    return await update(request.app.state.redis, job_id, status="done", result=results)
