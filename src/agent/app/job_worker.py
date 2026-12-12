"""arq worker for durable jobs. Public API: `process_job`, `WorkerSettings`, `serve_job_worker`.

Does not import the FastAPI app. Opens Redis, LLM, and MCP via existing wiring.
Prefer `MCP_URL`. Logs go to stderr.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Mapping
from typing import Any

from src.agent.adapters.job_lock import hold_job_lock
from src.agent.adapters.llm_litellm import LiteLlm
from src.agent.adapters.redis_pool import close, connect
from src.agent.app.config import load_agent_config
from src.agent.app.job_runner import run_job
from src.agent.app.wiring import open_mcp

_log = logging.getLogger("job_worker")


def _configure_logging() -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(handler)
    root.setLevel(logging.INFO)


async def process_job(ctx: dict[str, Any], job_id: str) -> None:
    """Re-read Redis and run or resume one job under a lock."""
    redis = ctx["redis"]
    env = ctx["env"]
    llm = ctx["llm"]
    mcp = ctx["mcp"]

    async def work() -> None:
        await run_job(redis, env, llm, mcp, job_id)

    acquired = await hold_job_lock(redis, job_id, work)
    if not acquired:
        _log.info("skip job %s: lock held", job_id)


async def on_startup(ctx: dict[str, Any]) -> None:
    _configure_logging()
    env = dict(os.environ)
    ctx["env"] = env
    ctx["redis"] = connect(env.get("REDIS_URL", "redis://127.0.0.1:6379/0"))
    cfg = load_agent_config(env)
    fallback = (env.get("LLM_FALLBACK_MODEL") or "").strip() or None
    ctx["llm"] = LiteLlm(model=cfg.model, api_key=cfg.api_key, fallback_model=fallback)
    ctx["mcp"] = open_mcp(env)
    _log.info("job worker ready")


async def on_shutdown(ctx: dict[str, Any]) -> None:
    mcp = ctx.get("mcp")
    if mcp is not None:
        mcp.close()
    await close()


class WorkerSettings:
    """arq settings. `redis_settings` is filled by `serve_job_worker`."""

    functions = [process_job]
    on_startup = on_startup
    on_shutdown = on_shutdown
    redis_settings = None


def serve_job_worker(environ: Mapping[str, str] | None = None) -> None:
    """Run the arq worker until interrupted."""
    from arq.connections import RedisSettings
    from arq.worker import run_worker

    _configure_logging()
    env = dict(os.environ if environ is None else environ)
    url = env.get("REDIS_URL", "redis://127.0.0.1:6379/0")
    WorkerSettings.redis_settings = RedisSettings.from_dsn(url)
    _log.info("starting job worker on %s", url)
    run_worker(WorkerSettings)
