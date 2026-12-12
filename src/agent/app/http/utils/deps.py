"""Shared request gates. Public API: `get_llm`."""

import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Request
from fastapi.responses import JSONResponse

from src.agent.adapters.api_keys import AuthDenied, key_hash, lookup
from src.agent.adapters.key_budget import charge, maybe_alert_key_budget
from src.agent.adapters.rate_limit import hit
from src.agent.adapters.structured_log import AdmitContext, log_rate_limited
from src.agent.app.wiring import build_agent
from src.agent.core.pii_mask import mask_pii


@dataclass(frozen=True)
class AdmitOk:
    digest: str
    context: AdmitContext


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


def _agent(llm, env, mcp, autonomy: str = "confirm"):
    """One agent session. Ask and jobs both use this."""
    return build_agent(
        llm=llm,
        mcp=mcp,
        search=None if mcp is not None else (lambda _query, _k: []),
        environ=env,
        autonomy=autonomy,
    )


def _seeded_admin(request: Request) -> str | None:
    """Digest of `API_ADMIN_TOKEN` when that hash is the owner-less seed row."""
    store = getattr(request.app.state, "key_store", None)
    token = (request.app.state.env.get("API_ADMIN_TOKEN") or "").strip()
    if store is None or not token or token == "<REPLACE_ME>":
        return None
    digest = key_hash(token)
    if store.contains(digest) and store.owner(digest) is None:
        return digest
    return None


async def require_bearer(request: Request) -> JSONResponse | str:
    """Hash of a valid bearer. 401 when it is missing or unknown. No rate or budget hit."""
    token = _bearer(request)
    if token is None:
        return JSONResponse({"error": "missing api key"}, status_code=401)
    try:
        return await lookup(
            request.app.state.redis,
            token,
            getattr(request.app.state, "key_store", None),
        )
    except AuthDenied:
        return JSONResponse({"error": "unknown api key"}, status_code=401)


def role_of(request: Request, digest: str) -> str:
    """`admin` for the seeded admin key, otherwise `user`."""
    if digest == _seeded_admin(request):
        return "admin"
    return "user"


async def require_admin(request: Request) -> JSONResponse | AdmitOk:
    """`_admit`, then the seeded admin key only."""
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    if admitted.digest != _seeded_admin(request):
        return JSONResponse({"error": "admin key required"}, status_code=403)
    return admitted


async def _admit(request: Request) -> JSONResponse | AdmitOk:
    """Bearer, rate limit, and budget. The key hash, or an error response."""
    token = _bearer(request)
    if token is None:
        return JSONResponse({"error": "missing api key"}, status_code=401)
    redis = request.app.state.redis
    try:
        digest = await lookup(redis, token, getattr(request.app.state, "key_store", None))
    except AuthDenied:
        return JSONResponse({"error": "unknown api key"}, status_code=401)
    env = request.app.state.env
    limit = int(env.get("API_RATE_LIMIT", "60"))
    decision = await hit(
        redis,
        digest,
        limit=limit,
        window_seconds=int(env.get("API_RATE_WINDOW_SECONDS", "60")),
        now=time.time(),
    )
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    if decision.status == 429:
        raw = await redis.get(f"budget:{digest}:{day}")
        spent = float(raw) if raw else 0.0
        log_rate_limited(
            trace_id=uuid.uuid4().hex,
            admit=AdmitContext(0, spent, cap),
        )
        return JSONResponse(
            {"error": "rate limit"}, status_code=429, headers=decision.headers
        )
    budget = await charge(redis, digest, 0, cap_usd=cap, day=day)
    if budget.status == 402:
        maybe_alert_key_budget(
            spent_usd=float(budget.body.get("spent_usd", budget.spent_usd or 0)),
            cap_usd=cap,
            trace_id=uuid.uuid4().hex,
        )
        return JSONResponse(budget.body, status_code=402)
    remaining = max(0, decision.limit - decision.count)
    context = AdmitContext(remaining, budget.spent_usd or 0.0, cap)
    return AdmitOk(digest, context)