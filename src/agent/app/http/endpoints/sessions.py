"""Session routes. Owner scope is the bearer hash from `_admit`."""

import asyncio
import json
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src.agent.adapters import semantic_cache
from src.agent.adapters.key_budget import charge
from src.agent.adapters.llm_litellm import LlmUnavailable
from src.agent.adapters.structured_log import AdmitContext, log_request
from src.agent.app.config import load_agent_config
from src.agent.app.http.utils.deps import _admit, _agent, get_llm
from src.agent.app.http.utils.guardrails import blocked_injection, guarded_question, unavailable
from src.agent.app.http.utils.sse import _playback
from src.agent.app.schemas import AskRequest
from src.agent.app.wiring import _latest_prompt
from src.agent.core.loop import Session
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


def _stored_answer(trace, pending) -> str | None:
    """Text kept for the next session turn. A confirm pause is kept; other stops are not."""
    if trace.stop == "answer":
        return trace.answer
    if trace.stop != "confirm":
        return None
    if (trace.answer or "").strip():
        return trace.answer
    name = ""
    args = None
    if pending is not None:
        name = pending.name
        args = dict(pending.args)
    elif trace.confirm_asked:
        item = trace.confirm_asked[-1]
        name = str(item.get("tool") or "")
        raw = item.get("args")
        args = dict(raw) if isinstance(raw, dict) else None
    else:
        for step in reversed(trace.steps):
            if step.kind == "confirm" and step.name:
                name = step.name
                args = dict(step.args)
                break
    if name and args is not None:
        rendered = json.dumps(args, sort_keys=True, default=str)
        return f"A tool is waiting for confirmation: {name} {rendered}"
    if name:
        return f"A tool is waiting for confirmation: {name}"
    return "A tool is waiting for confirmation."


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
    if not request.app.state.session_store.delete(session_id, admitted.digest):
        return JSONResponse({"error": "unknown session"}, status_code=404)
    return {"session_id": session_id}


@router.post("/sessions/{session_id}/ask")
async def ask_session(session_id: str, body: AskRequest, request: Request, llm=Depends(get_llm)):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    store = request.app.state.session_store
    prior = store.load(session_id, owner=admitted.digest)
    if prior is None:
        return JSONResponse({"error": "unknown session"}, status_code=404)
    question, guardrails_ms, blocked = guarded_question(body.question)
    if blocked:
        return blocked_injection(question, guardrails_ms, admitted.context)
    env = request.app.state.env
    redis = request.app.state.redis
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    agent = _agent(llm, env, request.app.state.mcp, body.autonomy)
    version = env.get("AGENT_PROMPT", "").strip() or _latest_prompt()
    scope = semantic_cache.scope_key(
        model=load_agent_config(env).model,
        prompt_version=version,
        autonomy=body.autonomy,
        tool_fingerprint=",".join(sorted(agent.tool_names)),
        index_version=request.app.state.index_version,
        session_id=session_id,
        history_fingerprint="\n".join(f"{role}\n{content}" for role, content in prior),
    )
    embed = getattr(request.app.state, "semantic_embed", None)
    vector = None
    if embed is not None:
        vector = await asyncio.to_thread(embed, question)
        hit = await semantic_cache.lookup(
            redis, scope, vector, min_cosine=semantic_cache.min_cosine(env)
        )
        if hit is not None:
            store.append_exchange(session_id, question, hit)

            async def hit_chunks():
                for line in _playback("answer", hit):
                    yield line

            return StreamingResponse(hit_chunks(), media_type="text/event-stream")
    started = time.perf_counter()
    try:
        trace = await agent.arun(question, Session(history=_history_messages(prior)))
    except LlmUnavailable:
        return unavailable()
    e2e_ms = (time.perf_counter() - started) * 1000
    trace.guardrails_ms = guardrails_ms
    budget = await charge(redis, admitted.digest, trace.usd, cap_usd=cap, day=day)
    log_request(
        trace,
        trace_id=uuid.uuid4().hex,
        e2e_ms=e2e_ms,
        admit=AdmitContext(
            rate_limit_remaining=admitted.context.rate_limit_remaining,
            budget_spent_usd=budget.spent_usd or admitted.context.budget_spent_usd,
            budget_cap_usd=cap,
        ),
    )
    saved = _stored_answer(trace, agent.pending)
    if saved is not None:
        store.append_exchange(session_id, question, saved)
    if vector is not None and trace.stop == "answer" and trace.answer:
        ttl = int(env.get("RESPONSE_CACHE_TTL_SECONDS", "86400"))
        await semantic_cache.remember(
            redis, scope, vector, trace.answer, ttl=ttl, error=False
        )

    async def chunks():
        for line in _playback(trace.stop, trace.answer):
            yield line

    return StreamingResponse(chunks(), media_type="text/event-stream")
