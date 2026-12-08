"""HTTP gateway. Public API: `create_app`, `get_llm`."""

import json
import os
import time
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone

from fastapi import BackgroundTasks, Depends, FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.api_keys import AuthDenied, lookup
from src.agent.adapters.job_store import create, get, update
from src.agent.adapters.key_budget import charge
from src.agent.adapters.rate_limit import hit
from src.agent.adapters.response_cache import cache_key, fetch, store
from src.agent.adapters.structured_log import log_request
from src.agent.app.config import load_agent_config
from src.agent.app.lifespan import lifespan
from src.agent.app.schemas import AskRequest, AskResponse
from src.agent.app.wiring import _latest_prompt, build_agent
from src.agent.core.injection import reject_prompt_injection
from src.agent.core.loop import Session
from src.agent.core.pii_mask import mask_pii
from src.agent.domain.types import Message


def get_llm(request: Request):
    """The process-wide model. Tests replace this with `dependency_overrides`."""
    return request.app.state.llm


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        return None
    token = header.removeprefix("Bearer ").strip()
    return token or None


def _guard_question(question: str) -> str:
    """Mask PII before the loop. Ask rejects a poisoned notice before `arun`."""
    return mask_pii(question)


def _stateless(body: AskRequest) -> bool:
    session = body.session
    return session is None or (session.session_id is None and not session.history)


def _sse(kind: str, payload: dict) -> str:
    """One server-sent event. Only `token`, `done`, and `error` are allowed."""
    if kind not in {"token", "done", "error"}:
        raise ValueError(kind)
    return f"event: {kind}\ndata: {json.dumps(payload)}\n\n"


def _run_session(body: AskRequest) -> Session | None:
    if _stateless(body) or body.session is None:
        return None
    history = [Message(role=turn.role, content=turn.content) for turn in body.session.history]
    return Session(history=history)


def _agent(llm, env, mcp, autonomy: str = "confirm"):
    """One agent session. Ask and jobs both use this."""
    return build_agent(
        llm=llm,
        mcp=mcp,
        search=None if mcp is not None else (lambda _query, _k: []),
        environ=env,
        autonomy=autonomy,
    )


async def _admit(request: Request) -> JSONResponse | str:
    """Bearer, rate limit, and budget. The key hash, or an error response."""
    token = _bearer(request)
    if token is None:
        return JSONResponse({"error": "missing api key"}, status_code=401)
    redis = request.app.state.redis
    try:
        digest = await lookup(redis, token)
    except AuthDenied:
        return JSONResponse({"error": "unknown api key"}, status_code=401)
    env = request.app.state.env
    decision = await hit(
        redis,
        digest,
        limit=int(env.get("API_RATE_LIMIT", "60")),
        window_seconds=int(env.get("API_RATE_WINDOW_SECONDS", "60")),
        now=time.time(),
    )
    if decision.status == 429:
        return JSONResponse({"error": "rate limit"}, status_code=429, headers=decision.headers)
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    budget = await charge(redis, digest, 0, cap_usd=cap, day=day)
    if budget.status == 402:
        return JSONResponse(budget.body, status_code=402)
    return digest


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


def create_app(environ: Mapping[str, str] | None = None) -> FastAPI:
    """Build the app. Lifespan runs when the server starts, not per request."""
    app = FastAPI(lifespan=lifespan)
    app.state.env = dict(os.environ if environ is None else environ)
    app.state.sessions = {}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/ask", response_model=AskResponse)
    async def ask(body: AskRequest, request: Request, llm=Depends(get_llm)):
        question = _guard_question(body.question)
        admitted = await _admit(request)
        if isinstance(admitted, JSONResponse):
            return admitted
        if reject_prompt_injection(question):
            return JSONResponse({"error": "prompt injection"}, status_code=400)
        digest = admitted
        env = request.app.state.env
        redis = request.app.state.redis
        cap = float(env.get("API_KEY_BUDGET_USD", "10"))
        day = datetime.now(timezone.utc).date().isoformat()
        agent = _agent(llm, env, request.app.state.mcp, body.autonomy)
        version = env.get("AGENT_PROMPT", "").strip() or _latest_prompt()
        key = cache_key(
            question=question,
            model=load_agent_config(env).model,
            prompt_version=version,
            autonomy=body.autonomy,
            tool_fingerprint=",".join(sorted(agent.tool_names)),
        )
        if _stateless(body):
            cached = await fetch(redis, key)
            if cached is not None:
                return AskResponse(answer=cached, stop="answer")
        trace = await agent.arun(question, _run_session(body))
        log_request(trace, trace_id=uuid.uuid4().hex)
        await charge(redis, digest, trace.usd, cap_usd=cap, day=day)
        if _stateless(body) and trace.stop == "answer" and trace.answer:
            ttl = int(env.get("RESPONSE_CACHE_TTL_SECONDS", "86400"))
            await store(redis, key, trace.answer, ttl=ttl, error=False)
        return AskResponse(answer=trace.answer, stop=trace.stop)

    @app.post("/v1/ask/stream")
    async def ask_stream(body: AskRequest, request: Request, llm=Depends(get_llm)):
        result = await ask(body, request, llm)
        if isinstance(result, JSONResponse):
            return result

        async def chunks():
            answer = result.answer or ""
            if result.stop == "answer" and answer:
                yield _sse("token", {"text": answer})
                yield _sse("done", {"stop": "answer", "answer": answer})
            else:
                yield _sse("error", {"stop": result.stop, "answer": answer})

        return StreamingResponse(chunks(), media_type="text/event-stream")

    @app.post("/v1/jobs/listing-batch", status_code=202)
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

    @app.post("/v1/jobs/shortlist-compare", status_code=202)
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

    @app.get("/v1/jobs/{job_id}")
    async def read_job(job_id: str, request: Request):
        admitted = await _admit(request)
        if isinstance(admitted, JSONResponse):
            return admitted
        record = await get(request.app.state.redis, job_id)
        if record is None:
            return JSONResponse({"error": "unknown job"}, status_code=404)
        return record

    @app.post("/v1/jobs/{job_id}/confirm")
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

    return app
