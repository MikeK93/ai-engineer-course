"""Model name and token prices. Public API: `PRICE_IN`, `PRICE_OUT`, `load_agent_config`.

Prices are USD per million tokens. The litellm adapter and the loop both use
`tokens * price / 1_000_000`. This module does not call the model.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass

PRICE_IN = 0.15
PRICE_OUT = 0.60
# Date the prices below were last checked against the provider page.
PRICE_AS_OF = "2026-12-07"
# USD per 1000 requests. Embeddings and rerank run locally, and the bench runs no judge.
EMBED_USD_PER_1000 = 0.0
RERANK_USD_PER_1000 = 0.0
JUDGE_USD_PER_1000 = 0.0
_DEFAULT_MODEL = "openrouter/openai/gpt-4o-mini"
_PLACEHOLDER = "<REPLACE_ME>"


@dataclass(frozen=True)
class AgentConfig:
    """What one process uses to call OpenRouter. `api_key` is None when unset."""

    model: str
    api_key: str | None
    price_in: float = PRICE_IN
    price_out: float = PRICE_OUT


def load_agent_config(environ: Mapping[str, str] | None = None) -> AgentConfig:
    """Read `AGENT_MODEL` and `OPENROUTER_API_KEY`. A blank model keeps the default."""
    env = os.environ if environ is None else environ
    model = env.get("AGENT_MODEL", "").strip() or _DEFAULT_MODEL
    key = env.get("OPENROUTER_API_KEY", "").strip()
    if not key or key == _PLACEHOLDER:
        key = None
    return AgentConfig(model=model, api_key=key)
