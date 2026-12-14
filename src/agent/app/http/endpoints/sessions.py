"""Session routes. Owner scope is the bearer hash from `_admit`.

`POST /sessions/{id}/ask` is the live SSE path. One Redis slot covers the turn
and a delete of that session. The slot does not make a local SQLite file shared.
"""

import asyncio
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src.agent.adapters import semantic_cache
from src.agent.adapters.key_budget import charge
from src.agent.adapters.session_slot import SessionSlot
from src.agent.adapters.structured_log import AdmitContext
from src.agent.app.config import load_agent_config
from src.agent.app.http.live import Spend, live_events
from src.agent.app.http.utils.deps import _admit, _agent, get_llm
from src.agent.app.http.utils.guardrails import blocked_injection, guarded_question
from src.agent.app.http.utils.sse import SSE_HEADERS
from src.agent.app.schemas import StreamAskRequest
from src.agent.app.wiring import _latest_prompt
from src.agent.core.loop import Session
from src.agent.core.pii_mask import mask_pii
from src.agent.domain.trace import Trace
from src.agent.domain.types import Message

router = APIRouter()


def _history_messages(turns: list[tuple[str, str]]) -> list[Message]:
    messages: list[Message] = []
    for role, content in turns:
        if role == "user":
            messages.append(Message(role="user", content=content))
        elif role == "assistant":
            messages.append(Message(role="assistant", content=content))
    return messages


@router.post("/sessions")
async def open_session(request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    return {"session_id": request.app.state.session_store.create(admitted.digest)}


@router.get("/sessions")
async def list_sessions(request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    ids = request.app.state.session_store.list_ids(admitted.digest)
    return {"sessions": [{"session_id": session_id} for session_id in ids]}


@router.delete("/sessions/{session_id}")
async def remove_session(session_id: str, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    slot = SessionSlot(request.app.state.redis, admitted.digest, session_id, uuid.uuid4().hex)
    if not await slot.acquire():
        return JSONResponse({"error": "session busy"}, status_code=409)
    try:
        if not request.app.state.session_store.delete(session_id, admitted.digest):
            return JSONResponse({"error": "unknown session"}, status_code=404)
        return {"session_id": session_id}
    finally:
        await slot.release()


@router.post("/sessions/{session_id}/ask")
async def ask_session(
    session_id: str, body: StreamAskRequest, request: Request, llm=Depends(get_llm)
):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    env = request.app.state.env
    redis = request.app.state.redis
    store = request.app.state.session_store
    slot = SessionSlot(redis, admitted.digest, session_id, uuid.uuid4().hex)
    if not await slot.acquire():
        return JSONResponse({"error": "session busy"}, status_code=409)
    prior = store.load(session_id, owner=admitted.digest)
    if prior is None:
        await slot.release()
        return JSONResponse({"error": "unknown session"}, status_code=404)
    question, guardrails_ms, blocked = guarded_question(body.question)
    if blocked:
        await slot.release()
        return blocked_injection(question, guardrails_ms, admitted.context)
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    agent = _agent(llm, env, request.app.state.mcp, body.autonomy)
    version = env.get("AGENT_PROMPT", "").strip() or _latest_prompt()
    model = load_agent_config(env).model
    scope = semantic_cache.scope_key(
        model=model,
        prompt_version=version,
        autonomy=body.autonomy,
        tool_fingerprint=",".join(sorted(agent.tool_names)),
        index_version=request.app.state.index_version,
        session_id=session_id,
        history_fingerprint="\n".join(f"{role}\n{content}" for role, content in prior),
    )
    embed = getattr(request.app.state, "semantic_embed", None)
    vector = None
    cached = None
    if embed is not None:
        vector = await asyncio.to_thread(embed, question)
        cached = await semantic_cache.lookup_stream(
            redis, scope, vector, min_cosine=semantic_cache.min_cosine(env)
        )
    spend = Spend(
        AdmitContext(
            admitted.context.rate_limit_remaining,
            admitted.context.budget_spent_usd,
            cap,
        )
    )
    prices = load_agent_config(env)

    async def bill(usd: float) -> None:
        budget = await charge(redis, admitted.digest, usd, cap_usd=cap, day=day)
        spend.admit = AdmitContext(
            admitted.context.rate_limit_remaining,
            budget.spent_usd if budget.spent_usd is not None else admitted.context.budget_spent_usd,
            cap,
        )

    async def persist(trace: Trace) -> bool:
        if trace.stop != "answer" or not trace.answer:
            return True
        if not await slot.renew():
            return False
        store.append_exchange(session_id, question, trace.answer, unverified=trace.unverified)
        return True

    async def remember(answer: str) -> None:
        if vector is None:
            return
        masked = mask_pii(answer)
        ttl = int(env.get("RESPONSE_CACHE_TTL_SECONDS", "86400"))
        await semantic_cache.remember_stream(
            redis, scope, vector, masked, ttl=ttl, error=False, unverified=False
        )

    async def release() -> None:
        await slot.release()

    async def renew() -> bool:
        return await slot.renew()

    return StreamingResponse(
        live_events(
            agent,
            question,
            Session(history=_history_messages(prior)),
            guardrails_ms=guardrails_ms,
            spend=spend,
            cached_answer=cached,
            persist=persist,
            remember=remember if vector is not None else None,
            release=release,
            renew=renew,
            bill=bill,
            price_in=prices.price_in,
            price_out=prices.price_out,
            renew_s=slot.ttl / 2,
        ),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
