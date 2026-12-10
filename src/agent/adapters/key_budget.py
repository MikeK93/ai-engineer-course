"""Daily spend for one api-key hash. Public API: `charge`, `read_spent`, `maybe_alert_key_budget`.

`API_KEY_BUDGET_DISABLED=1` skips the cap so eval can run without a budget.
A denial is HTTP 402. HTTP 429 is only the rate-limit signal.
"""

import json
import logging
import os
from dataclasses import dataclass

from src.agent.adapters.structured_log import _append_jsonl

_alert_log = logging.getLogger("agent.alert")

_DISABLED = "API_KEY_BUDGET_DISABLED"


@dataclass(frozen=True)
class BudgetDecision:
    status: int
    body: dict
    spent_usd: float | None = None


async def read_spent(client, key_hash: str, *, day: str) -> float:
    """Spend so far on `day`. A missing counter is 0. Does not add cost."""
    raw = await client.get(f"budget:{key_hash}:{day}")
    return float(raw) if raw else 0.0


async def charge(
    client,
    key_hash: str,
    usd: float,
    *,
    cap_usd: float,
    day: str,
    tokens: int = 0,
    token_cap: int | None = None,
) -> BudgetDecision:
    """Add this call's cost. 402 once today's spend reaches the cap."""
    if os.environ.get(_DISABLED) == "1":
        return BudgetDecision(200, {}, spent_usd=0.0)
    spent = float(await client.incrbyfloat(f"budget:{key_hash}:{day}", usd))
    spent_tokens = None
    if token_cap is not None:
        spent_tokens = int(
            await client.incrby(f"budget:{key_hash}:{day}:tokens", tokens)
        )
    usd_over = spent >= cap_usd
    tokens_over = spent_tokens is not None and spent_tokens >= token_cap
    if not usd_over and not tokens_over:
        return BudgetDecision(200, {}, spent_usd=spent)
    body: dict = {
        "error": "daily key budget exceeded",
        "spent_usd": spent,
        "cap_usd": cap_usd,
    }
    if token_cap is not None:
        body["spent_tokens"] = spent_tokens
        body["token_cap"] = token_cap
    return BudgetDecision(402, body, spent_usd=spent)


def maybe_alert_key_budget(
    *, spent_usd: float, cap_usd: float, trace_id: str
) -> None:
    """One structured line on `agent.alert` and in `alerts.jsonl` at 80% of the daily cap."""
    if cap_usd <= 0 or spent_usd < 0.8 * cap_usd:
        return
    payload = {
        "alert": "key_budget_warning",
        "trace_id": trace_id,
        "spent_usd": spent_usd,
        "cap_usd": cap_usd,
    }
    _alert_log.info(json.dumps(payload))
    _append_jsonl("alerts.jsonl", payload)
