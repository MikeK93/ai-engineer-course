"""HTTP gateway. Public API: `create_app`, `get_llm`."""

import os
from collections.abc import Mapping

from fastapi import FastAPI, Request

from src.agent.app.lifespan import lifespan


def get_llm(request: Request):
    """The process-wide model. Tests replace this with `dependency_overrides`."""
    return request.app.state.llm


def create_app(environ: Mapping[str, str] | None = None) -> FastAPI:
    """Build the app. Lifespan runs when the server starts, not per request."""
    app = FastAPI(lifespan=lifespan)
    app.state.env = dict(os.environ if environ is None else environ)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
