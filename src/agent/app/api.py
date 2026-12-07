"""HTTP gateway. Public API: `create_app`, `get_llm`."""

import json
import os
import time
from collections.abc import Mapping
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src.agent.adapters.api_keys import AuthDenied, lookup
from src.agent.adapters.key_budget import charge
from src.agent.adapters.rate_limit import hit
from src.agent.adapters.response_cache import cache_key, fetch, store
from src.agent.app.config import load_agent_config
from src.agent.app.lifespan import lifespan
from src.agent.app.schemas import AskRequest, AskResponse
from src.agent.app.wiring import _latest_prompt, build_agent
from src.agent.core.loop import Session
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
    """PII mask and injection check. Pass-through until P3."""
    return question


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


def create_app(environ: Mapping[str, str] | None = None) -> FastAPI:
    """Build the app. Lifespan runs when the server starts, not per request."""
    app = FastAPI(lifespan=lifespan)
    app.state.env = dict(os.environ if environ is None else environ)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/ask", response_model=AskResponse)
    async def ask(body: AskRequest, request: Request, llm=Depends(get_llm)):
        question = _guard_question(body.question)
        token = _bearer(request)
        if token is None:
            return JSONResponse({"error": "missing api key"}, status_code=401)
        redis = request.app.state.redis
        try:
            digest = await lookup(redis, token)
        except AuthDenied:
            return JSONResponse({"error": "unknown api key"}, status_code=401)
        env = request.app.state.env
        window = int(env.get("API_RATE_WINDOW_SECONDS", "60"))
        decision = await hit(
            redis,
            digest,
            limit=int(env.get("API_RATE_LIMIT", "60")),
            window_seconds=window,
            now=time.time(),
        )
        if decision.status == 429:
            return JSONResponse({"error": "rate limit"}, status_code=429, headers=decision.headers)
        cap = float(env.get("API_KEY_BUDGET_USD", "10"))
        day = datetime.now(timezone.utc).date().isoformat()
        budget = await charge(redis, digest, 0, cap_usd=cap, day=day)
        if budget.status == 402:
            return JSONResponse(budget.body, status_code=402)
        mcp = request.app.state.mcp
        agent = build_agent(
            llm=llm,
            mcp=mcp,
            search=None if mcp is not None else (lambda _query, _k: []),
            environ=env,
            autonomy=body.autonomy,
        )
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

    return app
