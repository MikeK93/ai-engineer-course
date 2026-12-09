"""Process lifespan. Public API: `lifespan`.

One Redis client and, when `MCP_URL` is set, one HTTP MCP client. No stdio spawn.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from src.agent.adapters.llm_litellm import LiteLlm
from src.agent.adapters.redis_pool import close
from src.agent.adapters.redis_pool import connect
from src.agent.app.config import load_agent_config
from src.agent.app.wiring import open_mcp_http


@asynccontextmanager
async def lifespan(app) -> AsyncIterator[None]:
    """Connect shared clients once, then close them."""
    env = app.state.env
    app.state.redis = connect(env.get("REDIS_URL", "redis://127.0.0.1:6379/0"))
    url = (env.get("MCP_URL") or "").strip()
    app.state.mcp = open_mcp_http(url) if url else None
    cfg = load_agent_config(env)
    fallback = (env.get("LLM_FALLBACK_MODEL") or "").strip() or None
    app.state.llm = LiteLlm(model=cfg.model, api_key=cfg.api_key, fallback_model=fallback)
    try:
        yield
    finally:
        if app.state.mcp is not None:
            app.state.mcp.close()
        await close()
