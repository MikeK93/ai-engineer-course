"""arq worker for durable jobs. Public API: `process_job`, `WorkerSettings`, `serve_job_worker`.

Does not import the FastAPI app. Opens Redis, LLM, and MCP via existing wiring.
Prefer `MCP_URL`. Logs go to stderr.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from collections.abc import Mapping
from typing import Any

from src.agent.adapters.job_lock import hold_job_lock
from src.agent.adapters.job_store import get
from src.agent.adapters.llm_litellm import LiteLlm
from src.agent.adapters.redis_pool import close, connect
from src.agent.app.config import load_agent_config
from src.agent.app.job_runner import ingest_extract, run_job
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
    """Re-read Redis and run or resume one job under a lock.

    Stderr shows start, lock skip, and finish. Status hops are logged by the job store.
    The exception text stays off the log; the type name is enough to find the failure.
    """
    redis = ctx["redis"]
    env = ctx["env"]
    llm = ctx["llm"]
    mcp = ctx["mcp"]
    started = time.perf_counter()
    _log.info("job %s start", job_id)

    async def work() -> None:
        await run_job(redis, env, llm, mcp, job_id, ingest_extract(env))

    try:
        acquired = await hold_job_lock(redis, job_id, work)
    except Exception as exc:
        _log.error("job %s failed: %s", job_id, type(exc).__name__)
        raise
    elapsed = int((time.perf_counter() - started) * 1000)
    if not acquired:
        _log.info("job %s skip lock %dms", job_id, elapsed)
        return
    record = await get(redis, job_id)
    status = record.get("status") if isinstance(record, dict) else "missing"
    trace_id = record.get("trace_id") if isinstance(record, dict) else None
    if isinstance(trace_id, str) and trace_id:
        _log.info(
            "job %s finished status=%s trace_id=%s %dms", job_id, status, trace_id, elapsed
        )
    else:
        _log.info("job %s finished status=%s %dms", job_id, status, elapsed)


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
