"""GET /metrics. One snapshot: the four signal groups, job totals, queue depth, and budget used."""

from datetime import datetime, timezone

from fastapi import APIRouter, Request

from src.agent.adapters.job_store import queue_depth, summary
from src.agent.adapters.structured_log import metrics_snapshot

router = APIRouter()


@router.get("/metrics")
async def metrics(request: Request) -> dict:
    """Queue depth, plus the hottest key's spend today against the per-key cap."""
    body = metrics_snapshot()
    env = request.app.state.env
    redis = request.app.state.redis
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    day = datetime.now(timezone.utc).date().isoformat()
    spent = await _budget_used_usd(redis, day=day)
    body["jobs"] = await summary(redis)
    body["saturation"] = {
        "queue_depth": await queue_depth(redis),
        "rate_limit": int(env.get("API_RATE_LIMIT", "60")),
        "budget_cap_usd": cap,
        "budget_used_usd": spent,
        "budget_used_fraction": (spent / cap) if cap > 0 else None,
    }
    return body


async def _budget_used_usd(client, *, day: str) -> float:
    """Max spend among today's keys. Token counters (`:tokens`) are skipped.

    shortcut: SCAN of today's budget keys on each GET /metrics.
    """
    peak = 0.0
    async for key in client.scan_iter(match=f"budget:*:{day}"):
        name = key.decode() if isinstance(key, bytes) else str(key)
        if name.endswith(":tokens") or not name.endswith(f":{day}"):
            continue
        raw = await client.get(key)
        if raw is None:
            continue
        try:
            peak = max(peak, float(raw))
        except (TypeError, ValueError):
            continue
    return peak
