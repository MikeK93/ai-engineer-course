"""Daily spend for one api-key hash. Public API: `charge`.

`API_KEY_BUDGET_DISABLED=1` skips the cap so eval can run without a budget.
A denial is HTTP 402. HTTP 429 is only the rate-limit signal.
"""

import os
from dataclasses import dataclass

_DISABLED = "API_KEY_BUDGET_DISABLED"


@dataclass(frozen=True)
class BudgetDecision:
    status: int
    body: dict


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
        return BudgetDecision(200, {})
    spent = float(await client.incrbyfloat(f"budget:{key_hash}:{day}", usd))
    spent_tokens = None
    if token_cap is not None:
        spent_tokens = int(
            await client.incrby(f"budget:{key_hash}:{day}:tokens", tokens)
        )
    usd_over = spent >= cap_usd
    tokens_over = spent_tokens is not None and spent_tokens >= token_cap
    if not usd_over and not tokens_over:
        return BudgetDecision(200, {})
    body: dict = {
        "error": "daily key budget exceeded",
        "spent_usd": spent,
        "cap_usd": cap_usd,
    }
    if token_cap is not None:
        body["spent_tokens"] = spent_tokens
        body["token_cap"] = token_cap
    return BudgetDecision(402, body)
