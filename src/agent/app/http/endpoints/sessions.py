"""Session routes. Owner scope is the bearer hash from `_admit`.

`POST /sessions/{id}/ask` is the live SSE path. One Redis slot covers the turn
and a delete of that session. The slot does not make a local SQLite file shared.
"""

import asyncio
import threading
import time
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
from src.agent.app.http.utils.deps import _admit, _agent, get_llm, investor_account
from src.agent.app.http.utils.guardrails import blocked_injection, guarded_question
from src.agent.app.http.utils.sse import SSE_HEADERS
from src.agent.app.schemas import ConfirmRequest, SessionRenameRequest, StreamAskRequest
from src.agent.app.wiring import _latest_prompt, call_local_write
from src.agent.core.confirm_card import allow_answer, confirm_reply
from src.agent.core.listing_context import listing_context
from src.agent.core.loop import Session
from src.agent.core.guardrail_events import note_turn
from src.agent.core.pii_mask import mask_pii
from src.agent.domain.sent import Sent
from src.agent.domain.trace import Trace
from src.agent.domain.types import Message

router = APIRouter()

_CARD_TOOLS = frozenset({"request_more_details", "submit_offer"})


class _HeldDecision:
    """Yes only while an Allow is inside the MCP call. The MCP thread can see it."""

    def __init__(self) -> None:
        self._depth = 0
        self._lock = threading.Lock()

    def hold(self) -> None:
        with self._lock:
            self._depth += 1

    def release(self) -> None:
        with self._lock:
            self._depth = max(0, self._depth - 1)

    def get(self) -> bool:
        with self._lock:
            return self._depth > 0


_listing_decision = _HeldDecision()


def listing_confirm(_message: str) -> bool:
    """Answer MCP elicitation. No, unless an Allow is in the call."""
    return _listing_decision.get()


def _mcp_lists(mcp, name: str) -> bool:
    """True when this client lists `name`. A double with no `tool_specs` is treated as listing it."""
    specs = getattr(mcp, "tool_specs", None)
    if not callable(specs):
        return True
    return any(getattr(spec, "name", "") == name for spec in specs())


def _history_messages(turns: list[tuple[str, str, str | None]]) -> list[Message]:
    messages: list[Message] = []
    for role, content, _created_at in turns:
        if role == "user":
            messages.append(Message(role="user", content=content))
        elif role == "assistant":
            messages.append(Message(role="assistant", content=content))
    return messages


@router.post("/listings/{listing_id}/thread")
async def open_listing_thread(listing_id: str, request: Request):
    """One thread for this investor and listing. The owner stored is the key hash."""
    if investor_account(request) is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    session_id = request.app.state.session_store.open_listing(admitted.digest, listing_id)
    return {"session_id": session_id}


@router.post("/ask/thread")
async def open_ask_thread(request: Request):
    """One conversation for this investor that is not tied to a listing."""
    if investor_account(request) is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    session_id = request.app.state.session_store.open_ask(admitted.digest)
    return {"session_id": session_id}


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
    store = request.app.state.session_store
    sessions = []
    ask_id = store.ask_session(admitted.digest)
    for session_id, listing_id, pending_tool, activity_at, display_name in store.list_owned(
        admitted.digest
    ):
        name = store.resolved_name(session_id, display_name)
        row: dict = {"session_id": session_id, "name": name}
        if activity_at:
            row["activity_at"] = activity_at
        if session_id == ask_id:
            row["ask"] = True
        if listing_id is not None:
            row["listing_id"] = listing_id
            row["waiting"] = bool(pending_tool)
            listing = request.app.state.listing_store.listing(listing_id)
            if listing is not None:
                row["listing_label"] = listing.address
            elif pending_tool:
                row["listing_label"] = "Listing"
            if pending_tool:
                waiting_card = store.card(session_id, admitted.digest)
                if waiting_card is not None:
                    tool, args = waiting_card
                    row["tool"] = tool
                    row["arguments"] = args
        sessions.append(row)
    return {"sessions": sessions}


@router.patch("/sessions/{session_id}")
async def rename_session(session_id: str, body: SessionRenameRequest, request: Request):
    if investor_account(request) is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    name = body.name.strip()
    if not name:
        return JSONResponse({"error": "name required"}, status_code=400)
    if not request.app.state.session_store.rename(session_id, admitted.digest, name):
        return JSONResponse({"error": "unknown session"}, status_code=404)
    return {"session_id": session_id, "name": name}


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


@router.get("/sessions/{session_id}/messages")
async def session_messages(session_id: str, request: Request):
    """Stored turns. A missing session and a caller who is not the investor owner look the same."""
    account = investor_account(request)
    turns = None
    if account is not None:
        turns = request.app.state.session_store.load(session_id, owner=account.key_hash)
    if turns is None:
        return JSONResponse({"error": "unknown session"}, status_code=404)
    tool_rows = request.app.state.session_store.message_tools(session_id)
    messages = []
    for index, (role, content, created_at) in enumerate(turns):
        item = {"role": role, "content": content}
        if created_at:
            item["at"] = created_at
        tools = tool_rows[index] if index < len(tool_rows) else []
        if tools:
            item["tools"] = tools
        messages.append(item)
    return {"messages": messages}


@router.get("/sessions/{session_id}/card")
async def waiting_card(session_id: str, request: Request):
    """Stored confirm card for the investor owner. Reading it does not clear it."""
    account = investor_account(request)
    waiting = None
    if account is not None:
        waiting = request.app.state.session_store.card(session_id, account.key_hash)
    if waiting is None:
        return JSONResponse({"error": "no card"}, status_code=404)
    tool, arguments = waiting
    return {"tool": tool, "arguments": arguments}


@router.post("/sessions/{session_id}/confirm")
async def confirm_card(session_id: str, request: Request, body: ConfirmRequest):
    """Allow or Deny the stored card. Allow does not call perform or resume.

    Allow and Deny append an assistant turn. Close only clears the card.
    """
    admitted = await _admit(request)
    if isinstance(admitted, JSONResponse):
        return admitted
    if investor_account(request) is None:
        return JSONResponse({"error": "investor required"}, status_code=403)
    store = request.app.state.session_store
    if store.load(session_id, owner=admitted.digest) is None:
        return JSONResponse({"error": "unknown session"}, status_code=404)
    listing_id = store.listing_for(session_id, admitted.digest)
    waiting = store.card(session_id, admitted.digest)
    if waiting is None:
        return JSONResponse({"error": "no card"}, status_code=409)
    tool, args = waiting
    mcp = getattr(request.app.state, "mcp", None)
    if mcp is not None:
        mcp.set_confirm(listing_confirm)
    if body.close:
        store.clear_card(session_id, admitted.digest)
        return {"allow": False}
    answer = allow_answer(tool, body.allow is True)
    if not answer:
        store.clear_card(session_id, admitted.digest)
        store.append_assistant(session_id, confirm_reply(tool, args, sent=False))
        return {"allow": False}
    if mcp is None:
        return JSONResponse({"error": "mcp unavailable"}, status_code=503)
    claimed = store.claim_card(session_id, admitted.digest)
    if claimed is None:
        return JSONResponse({"error": "no card"}, status_code=409)
    tool, args = claimed
    if _mcp_lists(mcp, tool):
        _listing_decision.hold()
        try:
            outcome = await mcp.acall(tool, dict(args), time.monotonic() + 30)
        finally:
            _listing_decision.release()
    else:
        # The corpus server often lists search only. The offer still lives on the local ledger.
        outcome = call_local_write(
            request.app.state.env, session_id, tool, dict(args), time.monotonic() + 30
        )
    if outcome.status != "ok":
        written = listing_id is not None and any(
            row.tool == tool and row.arguments == args
            for row in request.app.state.sent_store.for_listing(listing_id)
        )
        if not written:
            store.restore_card(session_id, admitted.digest, tool, args)
        message = (outcome.text or "").strip() or "tool failed"
        return JSONResponse({"error": message}, status_code=502)
    if listing_id is not None:
        # The broker's sent record is per listing. A catalog session has none.
        request.app.state.sent_store.append(
            Sent(listing_id=listing_id, tool=tool, arguments=dict(args))
        )
    store.append_assistant(
        session_id,
        confirm_reply(tool, args, sent=True),
        tools=[{"name": tool, "status": "ok"}],
    )
    return {"allow": True}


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
    listing_id = store.listing_for(session_id, admitted.digest)
    listing_note = None
    if listing_id is not None:
        listing = request.app.state.listing_store.listing(listing_id)
        if listing is not None:
            listing_note = listing_context(listing)
    question, guardrails_ms, blocked = guarded_question(body.question)
    note_turn(
        request.app.state.event_store,
        time=datetime.now(timezone.utc),
        raw=body.question,
        masked=question,
        blocked=blocked,
        listing_id=listing_id,
        session_id=session_id,
    )
    if blocked:
        await slot.release()
        return blocked_injection(question, guardrails_ms, admitted.context)
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    autonomy = "confirm"
    agent = _agent(llm, env, request.app.state.mcp, autonomy, hold_writes=True)
    version = env.get("AGENT_PROMPT", "").strip() or _latest_prompt()
    model = load_agent_config(env).model
    scope = semantic_cache.scope_key(
        model=model,
        prompt_version=version,
        autonomy=autonomy,
        tool_fingerprint=",".join(sorted(agent.tool_names)),
        index_version=request.app.state.index_version,
        session_id=session_id,
        history_fingerprint="\n".join(
            f"{role}\n{content}" for role, content, _created_at in prior
        ),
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
        budget = await charge(
            redis,
            admitted.digest,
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

    async def persist(trace: Trace) -> bool:
        if trace.stop == "confirm":
            if not await slot.renew():
                return False
            pending = agent.pending
            if pending is not None and pending.name in _CARD_TOOLS:
                store.keep_card(session_id, admitted.digest, pending.name, dict(pending.args))
            store.append_user(session_id, question)
            return True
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
            extra_context=listing_note,
        ),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
