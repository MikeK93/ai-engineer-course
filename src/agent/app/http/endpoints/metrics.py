"""GET /metrics. One snapshot: the four signal groups, queue depth, and budget used."""

from fastapi import APIRouter, Request

from src.agent.adapters.job_store import queue_depth
from src.agent.adapters.structured_log import metrics_snapshot

router = APIRouter()


@router.get("/metrics")
async def metrics(request: Request) -> dict:
    """Replace the saturation note with queue depth and the budget and rate limits."""
    body = metrics_snapshot()
    env = request.app.state.env
    redis = request.app.state.redis
    cap = float(env.get("API_KEY_BUDGET_USD", "10"))
    spent = await _budget_used_usd(redis)
    body["saturation"] = {
        "queue_depth": await queue_depth(redis),
        "rate_limit": int(env.get("API_RATE_LIMIT", "60")),
        "budget_cap_usd": cap,
        "budget_used_usd": spent,
        "budget_used_fraction": (spent / cap) if cap > 0 else None,
    }
    return body


async def _budget_used_usd(client) -> float:
    """Sum today's key spend. Token counters live on a `:tokens` suffix and are skipped.

    shortcut: SCAN of budget:* on each GET /metrics, switch to a counter when many keys exist.
    """
    total = 0.0
    async for key in client.scan_iter(match="budget:*"):
        name = key.decode() if isinstance(key, bytes) else str(key)
        if name.endswith(":tokens"):
            continue
        raw = await client.get(key)
        if raw is None:
            continue
        try:
            total += float(raw)
        except (TypeError, ValueError):
            continue
    return total
