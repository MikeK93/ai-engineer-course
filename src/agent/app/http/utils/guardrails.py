"""Guardrail timing shared by /ask and /sessions.

Public API: `guarded_question`, `blocked_injection`, `unavailable`.
"""

import time
import uuid

from fastapi.responses import JSONResponse

from src.agent.adapters.structured_log import AdmitContext, log_request
from src.agent.app.http.utils.deps import _guard_question
from src.agent.core.injection import reject_prompt_injection
from src.agent.domain.trace import Trace


def guarded_question(raw: str) -> tuple[str, int, bool]:
    """Mask the question and reject injection. Returns question, elapsed ms, and blocked."""
    started = time.perf_counter()
    question = _guard_question(raw)
    blocked = reject_prompt_injection(question)
    return question, int((time.perf_counter() - started) * 1000), blocked


def blocked_injection(question: str, guardrails_ms: int, admit: AdmitContext) -> JSONResponse:
    """Log `stop=blocked` (that counts guard_block) and answer 400."""
    log_request(
        Trace(question=question, answer=None, stop="blocked", guardrails_ms=guardrails_ms),
        trace_id=uuid.uuid4().hex,
        e2e_ms=float(guardrails_ms),
        admit=admit,
    )
    return JSONResponse({"error": "prompt injection"}, status_code=400)


def unavailable() -> JSONResponse:
    """503 when the model cannot be reached. Same body as `/ask`."""
    return JSONResponse({"error": "llm unavailable"}, status_code=503)
