"""Session routes. Owner scope is the bearer hash from `_admit`."""

import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src.agent.adapters.key_budget import charge
from src.agent.adapters.structured_log import log_request
from src.agent.app.http.utils.deps import _admit, _agent, _guard_question, get_llm
from src.agent.app.http.utils.sse import _playback
from src.agent.app.schemas import AskRequest
from src.agent.core.injection import reject_prompt_injection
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
    return {"session_id": request.app.state.session_store.create(admitted)}


@router.get("/sessions")
async def list_sessions(request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    ids = request.app.state.session_store.list_ids(admitted)
    return {"sessions": [{"session_id": session_id} for session_id in ids]}


@router.delete("/sessions/{session_id}")
async def remove_session(session_id: str, request: Request):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    if not request.app.state.session_store.delete(session_id, admitted):
        return JSONResponse({"error": "unknown session"}, status_code=404)
    return {"session_id": session_id}


@router.post("/sessions/{session_id}/ask")
async def ask_session(session_id: str, body: AskRequest, request: Request, llm=Depends(get_llm)):
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    store = request.app.state.session_store
    prior = store.load(session_id, owner=admitted)
    if prior is None:
        return JSONResponse({"error": "unknown session"}, status_code=404)
    question = _guard_question(body.question)
    if reject_prompt_injection(question):
        return JSONResponse({"error": "prompt injection"}, status_code=400)
    env = request.app.state.env
    redis = request.app.state.redis
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    agent = _agent(llm, env, request.app.state.mcp, body.autonomy)
    trace = await agent.arun(question, Session(history=_history_messages(prior)))
    log_request(trace, trace_id=uuid.uuid4().hex)
    await charge(redis, admitted, trace.usd, cap_usd=cap, day=day)
    saved = _stored_answer(trace, agent.pending)
    if saved is not None:
        store.append_exchange(session_id, question, saved)

    async def chunks():
        for line in _playback(trace.stop, trace.answer):
            yield line

    return StreamingResponse(chunks(), media_type="text/event-stream")
