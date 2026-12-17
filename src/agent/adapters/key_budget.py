"""Daily spend for one account. Public API: `charge`, `read_spent`, `read_browser`, `clear_spent`, `clear_account`, `fill_spent`, `fill_account`, `maybe_alert_key_budget`.

Key usage is `budget:{key_hash}:{day}`. Browser usage is `budget:browser:{user_id}:{day}`.
The cap applies to the sum. A charge with no `user_id` only touches the key counter.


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


def _spent_key(key_hash: str, day: str) -> str:
    return f"budget:{key_hash}:{day}"


def _browser_key(user_id: str, day: str) -> str:
    return f"budget:browser:{user_id}:{day}"


async def _read(client, key: str) -> float:
    raw = await client.get(key)
    return float(raw) if raw else 0.0


async def read_spent(client, key_hash: str, *, day: str) -> float:
    """Key spend so far on `day`. A missing counter is 0. Does not add cost."""
    return await _read(client, _spent_key(key_hash, day))


async def read_browser(client, user_id: str, *, day: str) -> float:
    """Browser spend so far on `day`. A missing counter is 0. Does not add cost."""
    return await _read(client, _browser_key(user_id, day))


async def clear_spent(client, key_hash: str, *, day: str) -> None:
    """Drop today's key spend so the next charge starts from zero."""
    await client.delete(_spent_key(key_hash, day), f"{_spent_key(key_hash, day)}:tokens")


async def clear_account(client, key_hash: str, user_id: str, *, day: str) -> None:
    """Drop today's key spend and browser spend."""
    await clear_spent(client, key_hash, day=day)
    await client.delete(_browser_key(user_id, day))


async def fill_spent(client, key_hash: str, *, day: str, cap_usd: float) -> None:
    """Spend the key cap. The next charge is a 402 until the UTC day rolls."""
    await client.set(_spent_key(key_hash, day), cap_usd)


async def fill_account(client, key_hash: str, user_id: str, *, day: str, cap_usd: float) -> None:
    """Make key spend plus browser spend equal the cap."""
    browser = await read_browser(client, user_id, day=day)
    if browser >= cap_usd:
        await client.set(_spent_key(key_hash, day), 0)
        await client.set(_browser_key(user_id, day), cap_usd)
        return
    await client.set(_spent_key(key_hash, day), cap_usd - browser)


async def charge(
    client,
    key_hash: str,
    usd: float,
    *,
    cap_usd: float,
    day: str,
    tokens: int = 0,
    token_cap: int | None = None,
    user_id: str | None = None,
    bucket: str = "key",
) -> BudgetDecision:
    """Add this call's cost. 402 once key spend plus browser spend reaches the cap.

    `bucket="browser"` adds to the signed-in account. The default adds to the key.
    With no `user_id`, only the key counter is read, as before.
    """
    if os.environ.get(_DISABLED) == "1":
        return BudgetDecision(200, {}, spent_usd=0.0)
    if bucket == "browser":
        spent_here = float(await client.incrbyfloat(_browser_key(user_id or "", day), usd))
        total = await read_spent(client, key_hash, day=day) + spent_here
        spent_tokens = None
    else:
        spent_here = float(await client.incrbyfloat(_spent_key(key_hash, day), usd))
        spent_tokens = None
        if token_cap is not None:
            spent_tokens = int(
                await client.incrby(f"{_spent_key(key_hash, day)}:tokens", tokens)
            )
        browser = await read_browser(client, user_id, day=day) if user_id else 0.0
        total = spent_here + browser
    usd_over = total >= cap_usd
    tokens_over = spent_tokens is not None and spent_tokens >= token_cap
    if not usd_over and not tokens_over:
        return BudgetDecision(200, {}, spent_usd=total if user_id or bucket == "browser" else spent_here)
    body: dict = {
        "error": "daily key budget exceeded",
        "spent_usd": total,
        "cap_usd": cap_usd,
    }
    if token_cap is not None:
        body["spent_tokens"] = spent_tokens
        body["token_cap"] = token_cap
    return BudgetDecision(402, body, spent_usd=total)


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
