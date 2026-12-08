"""POST /ask and POST /ask/stream."""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src.agent.adapters.key_budget import charge
from src.agent.adapters.response_cache import cache_key, fetch, store
from src.agent.adapters.structured_log import log_request
from src.agent.app.config import load_agent_config
from src.agent.app.http.utils.deps import _admit, _agent, _guard_question, get_llm
from src.agent.app.http.utils.sse import _playback
from src.agent.app.schemas import AskRequest, AskResponse
from src.agent.app.wiring import _latest_prompt
from src.agent.core.injection import reject_prompt_injection
from src.agent.core.loop import Session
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


@router.post("/ask/stream")
async def ask_stream(body: AskRequest, request: Request, llm=Depends(get_llm)):
    result = await ask(body, request, llm)
    if isinstance(result, JSONResponse):
        return result

    async def chunks():
        for line in _playback(result.stop, result.answer):
            yield line

    return StreamingResponse(chunks(), media_type="text/event-stream")
