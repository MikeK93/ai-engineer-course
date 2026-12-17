"""Process lifespan. Public API: `lifespan`.

One Redis client and, when `MCP_URL` is set, one HTTP MCP client. No stdio spawn.
Job queue is inline for TestClient (passed environ) and arq in the process server.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from src.agent.adapters.api_keys import load_hashes
from src.agent.adapters.job_queue import ArqJobQueue, InlineJobQueue
from src.agent.adapters.key_store import SqliteKeyStore, seed_admin
from src.agent.adapters.llm_litellm import LiteLlm
from src.agent.adapters.redis_pool import close
from src.agent.adapters.redis_pool import connect
from src.agent.app.config import load_agent_config
from src.agent.app.job_runner import ingest_extract, run_job
from src.agent.app.wiring import open_mcp_http


@asynccontextmanager
async def lifespan(app) -> AsyncIterator[None]:
    """Connect shared clients once, then close them."""
    env = app.state.env
    app.state.redis = connect(env.get("REDIS_URL", "redis://127.0.0.1:6379/0"))
    key_db = (env.get("API_KEY_DB") or "").strip()
    # A passed-in environ (tests) must name the file. The process environ defaults it.
    if not key_db and app.state.env_is_process:
        key_db = "output/api_keys.sqlite"
    if key_db:
        app.state.key_store = SqliteKeyStore(key_db)
        seed_admin(app.state.key_store, env.get("API_ADMIN_TOKEN", ""))
        await load_hashes(app.state.redis, app.state.key_store.rows())
    else:
        app.state.key_store = None
    url = (env.get("MCP_URL") or "").strip()
    app.state.mcp = open_mcp_http(url) if url else None
    cfg = load_agent_config(env)
    fallback = (env.get("LLM_FALLBACK_MODEL") or "").strip() or None
    app.state.llm = LiteLlm(model=cfg.model, api_key=cfg.api_key, fallback_model=fallback)
    named = (env.get("CATALOG_FILTER_MODEL") or "").strip()
    if not named or named == "<REPLACE_ME>":
        named = cfg.model
    app.state.filter_llm = (
        LiteLlm(model=named, api_key=cfg.api_key, timeout=8) if cfg.api_key else None
    )
    mode = (env.get("JOB_QUEUE") or ("arq" if app.state.env_is_process else "inline")).strip().lower()
    app.state.arq_pool = None
    if mode == "arq":
        from arq import create_pool
        from arq.connections import RedisSettings

        app.state.arq_pool = await create_pool(
            RedisSettings.from_dsn(env.get("REDIS_URL", "redis://127.0.0.1:6379/0"))
        )
        app.state.job_queue = ArqJobQueue(app.state.arq_pool)
    else:

        async def _process(job_id: str) -> None:
            await run_job(
                app.state.redis,
                app.state.env,
                app.state.llm,
                app.state.mcp,
                job_id,
                ingest_extract(app.state.env),
            )

        app.state.job_queue = InlineJobQueue(_process)
    try:
        yield
    finally:
        if app.state.mcp is not None:
            app.state.mcp.close()
        pool = getattr(app.state, "arq_pool", None)
        if pool is not None:
            await pool.close()
        await close()
