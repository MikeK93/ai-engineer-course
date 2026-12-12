"""HTTP gateway. Public API: `create_app`, `get_llm`."""

import os
from collections.abc import Mapping

from fastapi import FastAPI

from src.agent.adapters.response_cache import index_version
from src.agent.adapters.session_store import SessionStore
from src.agent.adapters.structured_log import metrics_snapshot
from src.agent.app.http.endpoints.api_keys import router as api_keys_router
from src.agent.app.http.endpoints.ask import router as ask_router
from src.agent.app.http.endpoints.jobs import router as jobs_router
from src.agent.app.http.endpoints.sessions import router as sessions_router
from src.agent.app.http.utils.deps import get_llm
from src.agent.app.lifespan import lifespan

__all__ = ["create_app", "get_llm"]


def create_app(environ: Mapping[str, str] | None = None) -> FastAPI:
    """Build the app. Lifespan runs when the server starts, not per request."""
    app = FastAPI(lifespan=lifespan)
    app.state.env = dict(os.environ if environ is None else environ)
    app.state.env_is_process = environ is None
    app.state.index_version = index_version(app.state.env)
    app.state.session_store = SessionStore(app.state.env.get("SESSION_DB", "output/sessions.sqlite"))

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics")
    def metrics() -> dict:
        return metrics_snapshot()

    app.include_router(ask_router)
    app.include_router(jobs_router)
    app.include_router(sessions_router)
    app.include_router(api_keys_router)
    return app
