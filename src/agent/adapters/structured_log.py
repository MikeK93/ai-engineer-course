"""One JSON line per gateway request. Public API: `log_request`.

The line carries the trace id, stages, token counts, cost, and stop.
It does not carry the question or the answer.
"""

import json
import logging
from typing import Any

from src.agent.domain.trace import Trace

_log = logging.getLogger("agent.request")


def log_request(trace: Trace, *, trace_id: str) -> None:
    """Write one parseable line. `trace_id` is the request id."""
    stages: list[dict[str, Any]] = []
    for step in trace.steps:
        stage: dict[str, Any] = {"kind": step.kind, "name": step.name}
        if step.ms is not None:
            stage["ms"] = step.ms
        stages.append(stage)
    _log.info(
        json.dumps(
            {
                "trace_id": trace_id,
                "stages": stages,
                "tokens": {"in": trace.tokens_in, "out": trace.tokens_out},
                "cost": trace.usd,
                "stop": trace.stop,
            }
        )
    )
