"""POST /ask and POST /ask/stream."""

import asyncio
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src.agent.adapters import semantic_cache
from src.agent.adapters.key_budget import charge, maybe_alert_key_budget
from src.agent.adapters.llm_litellm import LlmUnavailable
from src.agent.adapters.response_cache import cache_key, fetch, store
from src.agent.adapters.structured_log import AdmitContext, log_request
from src.agent.app.config import load_agent_config
from src.agent.app.http.utils.deps import _admit, _agent, _guard_question, get_llm
from src.agent.app.http.utils.sse import _playback, _sse
from src.agent.app.schemas import AskRequest, AskResponse
from src.agent.app.wiring import _latest_prompt
from src.agent.core.injection import reject_prompt_injection
from src.agent.core.pii_mask import mask_pii
from src.agent.core.loop import Session
from src.agent.domain.trace import Trace
from src.agent.domain.types import Message

router = APIRouter()


def _stateless(body: AskRequest) -> bool:
    session = body.session
    return session is None or (session.session_id is None and not session.history)


def _run_session(body: AskRequest) -> Session | None:
    if _stateless(body) or body.session is None:
        return None
    history = [Message(role=turn.role, content=turn.content) for turn in body.session.history]
    return Session(history=history)


@router.post("/ask", response_model=AskResponse)
async def ask(body: AskRequest, request: Request, llm=Depends(get_llm)):
    guard_mark = time.perf_counter()
    question = _guard_question(body.question)
    guard_seconds = time.perf_counter() - guard_mark
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    guard_mark = time.perf_counter()
    blocked = reject_prompt_injection(question)
    guard_seconds += time.perf_counter() - guard_mark
    guardrails_ms = int(guard_seconds * 1000)
    if blocked:
        log_request(
            Trace(question=question, answer=None, stop="blocked", guardrails_ms=guardrails_ms),
            trace_id=uuid.uuid4().hex,
            e2e_ms=float(guardrails_ms),
            admit=admitted.context,
        )
        return JSONResponse({"error": "prompt injection"}, status_code=400)
    digest = admitted.digest
    admit_ctx = admitted.context
    env = request.app.state.env
    redis = request.app.state.redis
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    agent = _agent(llm, env, request.app.state.mcp, body.autonomy)
    version = env.get("AGENT_PROMPT", "").strip() or _latest_prompt()
    model = load_agent_config(env).model
    fingerprint = ",".join(sorted(agent.tool_names))
    key = cache_key(
        question=question,
        model=model,
        prompt_version=version,
        autonomy=body.autonomy,
        tool_fingerprint=fingerprint,
        index_version=request.app.state.index_version,
    )
    scope = semantic_cache.scope_key(
        model=model,
        prompt_version=version,
        autonomy=body.autonomy,
        tool_fingerprint=fingerprint,
        index_version=request.app.state.index_version,
    )
    vector = None
    if _stateless(body):
        cached = await fetch(redis, key)
        if cached is not None:
            return AskResponse(answer=cached, stop="answer")
        embed = getattr(request.app.state, "semantic_embed", None)
        if embed is not None:
            vector = await asyncio.to_thread(embed, question)
            hit = await semantic_cache.lookup(
                redis, scope, vector, min_cosine=semantic_cache.min_cosine(env)
            )
            if hit is not None:
                return AskResponse(answer=hit, stop="answer")
    started = time.perf_counter()
    try:
        trace = await agent.arun(question, _run_session(body))
    except LlmUnavailable:
        return JSONResponse({"error": "llm unavailable"}, status_code=503)
    e2e_ms = (time.perf_counter() - started) * 1000
    trace.guardrails_ms = guardrails_ms
    budget = await charge(redis, digest, trace.usd, cap_usd=cap, day=day)
    trace_id = uuid.uuid4().hex
    maybe_alert_key_budget(
        spent_usd=budget.spent_usd or admit_ctx.budget_spent_usd,
        cap_usd=cap,
        trace_id=trace_id,
    )
    log_request(
        trace,
        trace_id=trace_id,
        e2e_ms=e2e_ms,
        admit=AdmitContext(
            rate_limit_remaining=admit_ctx.rate_limit_remaining,
            budget_spent_usd=budget.spent_usd or admit_ctx.budget_spent_usd,
            budget_cap_usd=cap,
        ),
    )
    if _stateless(body) and trace.stop == "answer" and trace.answer:
        cached_answer = mask_pii(trace.answer)
        ttl = int(env.get("RESPONSE_CACHE_TTL_SECONDS", "86400"))
        await store(redis, key, cached_answer, ttl=ttl, error=False)
        if vector is not None:
            await semantic_cache.remember(
                redis, scope, vector, cached_answer, ttl=ttl, error=False
            )
    return AskResponse(answer=trace.answer, stop=trace.stop)


@router.post("/ask/stream")
async def ask_stream(body: AskRequest, request: Request, llm=Depends(get_llm)):
    result = await ask(body, request, llm)
    if isinstance(result, JSONResponse):
        if result.status_code == 503:
            async def error_chunks():
                yield _sse("error", {"stop": "unavailable", "answer": None})

            return StreamingResponse(error_chunks(), media_type="text/event-stream", status_code=503)
        return result

    async def chunks():
        for line in _playback(result.stop, result.answer):
            yield line

    return StreamingResponse(chunks(), media_type="text/event-stream")
