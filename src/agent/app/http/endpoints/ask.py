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
from src.agent.adapters.response_cache import cache_key, fetch, fetch_stream, store, store_stream
from src.agent.adapters.structured_log import AdmitContext, log_request
from src.agent.app.config import load_agent_config
from src.agent.app.http.live import Spend, live_events
from src.agent.app.http.utils.deps import _admit, _agent, get_llm, investor_account
from src.agent.app.http.utils.guardrails import blocked_injection, guarded_question, unavailable
from src.agent.app.http.utils.sse import SSE_HEADERS
from src.agent.app.schemas import AskRequest, AskResponse, StreamAskRequest
from src.agent.app.wiring import _latest_prompt
from src.agent.core.guardrail_events import note_turn
from src.agent.core.pii_mask import mask_pii
from src.agent.core.loop import Session
from src.agent.domain.types import Message

router = APIRouter()


def _stateless(body: AskRequest | StreamAskRequest) -> bool:
    session = body.session
    return session is None or (session.session_id is None and not session.history)


def _note_ask(request: Request, body: AskRequest | StreamAskRequest, digest: str, raw: str, masked: str, blocked: bool) -> None:
    session_id = None if body.session is None else body.session.session_id
    listing_id = None
    if session_id is not None:
        history = request.app.state.session_store.load(session_id, owner=digest)
        if history is None:
            session_id = None
        else:
            listing_id = request.app.state.session_store.listing_for(session_id, digest)
    note_turn(
        request.app.state.event_store,
        time=datetime.now(timezone.utc),
        raw=raw,
        masked=masked,
        blocked=blocked,
        listing_id=listing_id,
        session_id=session_id,
    )


def _run_session(body: AskRequest | StreamAskRequest) -> Session | None:
    if _stateless(body) or body.session is None:
        return None
    history = [Message(role=turn.role, content=turn.content) for turn in body.session.history]
    return Session(history=history)


@router.post("/ask", response_model=AskResponse)
async def ask(body: AskRequest, request: Request, llm=Depends(get_llm)):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    if investor_account(request) is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    question, guardrails_ms, blocked = guarded_question(body.question)
    _note_ask(request, body, admitted.digest, body.question, question, blocked)
    if blocked:
        return blocked_injection(question, guardrails_ms, admitted.context)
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
        return unavailable()
    e2e_ms = (time.perf_counter() - started) * 1000
    trace.guardrails_ms = guardrails_ms
    budget = await charge(
        redis,
        digest,
        trace.usd,
        cap_usd=cap,
        day=day,
        user_id=admitted.user_id,
        bucket=admitted.budget_bucket,
    )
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
async def ask_stream(body: StreamAskRequest, request: Request, llm=Depends(get_llm)):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    if investor_account(request) is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    question, guardrails_ms, blocked = guarded_question(body.question)
    _note_ask(request, body, admitted.digest, body.question, question, blocked)
    if blocked:
        return blocked_injection(question, guardrails_ms, admitted.context)
    digest = admitted.digest
    env = request.app.state.env
    redis = request.app.state.redis
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    agent = _agent(llm, env, request.app.state.mcp, body.autonomy)
    version = env.get("AGENT_PROMPT", "").strip() or _latest_prompt()
    model = load_agent_config(env).model
    fingerprint = ",".join(sorted(agent.tool_names))
    stateless = _stateless(body)
    key = None
    scope = None
    vector = None
    cached = None
    if stateless:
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
        cached = await fetch_stream(redis, key)
        embed = getattr(request.app.state, "semantic_embed", None)
        if cached is None and embed is not None:
            vector = await asyncio.to_thread(embed, question)
            cached = await semantic_cache.lookup_stream(
                redis, scope, vector, min_cosine=semantic_cache.min_cosine(env)
            )
    spend = Spend(admitted.context)
    prices = load_agent_config(env)

    async def bill(usd: float) -> None:
        budget = await charge(
            redis,
            digest,
            usd,
            cap_usd=cap,
            day=day,
            user_id=admitted.user_id,
            bucket=admitted.budget_bucket,
        )
        spend.admit = AdmitContext(
            admitted.context.rate_limit_remaining,
            budget.spent_usd if budget.spent_usd is not None else admitted.context.budget_spent_usd,
            cap,
        )
        maybe_alert_key_budget(
            spent_usd=spend.admit.budget_spent_usd,
            cap_usd=cap,
            trace_id=uuid.uuid4().hex,
        )

    async def remember(answer: str) -> None:
        masked = mask_pii(answer)
        ttl = int(env.get("RESPONSE_CACHE_TTL_SECONDS", "86400"))
        if key is not None:
            await store_stream(redis, key, masked, ttl=ttl, error=False, unverified=False)
        if scope is not None and vector is not None:
            await semantic_cache.remember_stream(
                redis, scope, vector, masked, ttl=ttl, error=False, unverified=False
            )

    return StreamingResponse(
        live_events(
            agent,
            question,
            _run_session(body),
            guardrails_ms=guardrails_ms,
            spend=spend,
            cached_answer=cached,
            remember=remember if stateless else None,
            bill=bill,
            price_in=prices.price_in,
            price_out=prices.price_out,
        ),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
