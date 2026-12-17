"""HTTP gateway. Public API: `create_app`, `get_llm`."""

import os
import secrets
from collections.abc import Mapping

from fastapi import FastAPI

from src.agent.adapters.api_keys import mint_key_hash
from src.agent.adapters.event_store import DEFAULT_EVENT_DB, SqliteEventStore
from src.agent.adapters.listing_store import DEFAULT_LISTING_DB, SqliteListingStore
from src.agent.adapters.response_cache import index_version
from src.agent.adapters.sent_store import DEFAULT_SENT_DB, SqliteSentStore
from src.agent.adapters.session_store import SessionStore
from src.agent.adapters.user_store import SqliteUserStore
from src.agent.adapters.watchlist_store import DEFAULT_WATCHLIST_DB, SqliteWatchlistStore
from src.agent.app.http.endpoints.admin import router as admin_router
from src.agent.app.http.endpoints.api_keys import router as api_keys_router
from src.agent.app.http.endpoints.ask import router as ask_router
from src.agent.app.http.endpoints.desk import router as desk_router
from src.agent.app.http.endpoints.jobs import router as jobs_router
from src.agent.app.http.endpoints.login import router as login_router
from src.agent.app.http.endpoints.metrics import router as metrics_router
from src.agent.app.http.endpoints.search import router as search_router
from src.agent.app.http.endpoints.sessions import router as sessions_router
from src.agent.app.http.endpoints.sources import router as sources_router
from src.agent.app.http.endpoints.users import router as users_router
from src.agent.app.http.endpoints.watchlist import router as watchlist_router
from src.agent.app.http.utils.deps import get_llm
from src.agent.app.lifespan import lifespan
from src.agent.core.accounts import bootstrap_admin

__all__ = ["create_app", "get_llm"]

_PLACEHOLDER = "<REPLACE_ME>"


def _configured(env: Mapping[str, str], name: str) -> str:
    raw = (env.get(name) or "").strip()
    if not raw or raw == _PLACEHOLDER:
        return ""
    return raw


def create_app(environ: Mapping[str, str] | None = None) -> FastAPI:
    """Build the app. Lifespan runs when the server starts, not per request."""
    app = FastAPI(lifespan=lifespan)
    app.state.env = dict(os.environ if environ is None else environ)
    app.state.env_is_process = environ is None
    app.state.index_version = index_version(app.state.env)
    app.state.session_store = SessionStore(app.state.env.get("SESSION_DB", "output/sessions.sqlite"))
    app.state.user_store = SqliteUserStore(app.state.env.get("USER_DB", "output/users.sqlite"))
    app.state.listing_store = SqliteListingStore(
        app.state.env.get("LISTING_DB", DEFAULT_LISTING_DB)
    )
    app.state.event_store = SqliteEventStore(app.state.env.get("EVENT_DB", DEFAULT_EVENT_DB))
    app.state.watchlist_store = SqliteWatchlistStore(
        app.state.env.get("WATCHLIST_DB", DEFAULT_WATCHLIST_DB)
    )
    app.state.sent_store = SqliteSentStore(app.state.env.get("SENT_DB", DEFAULT_SENT_DB))
    # shortcut: a generated secret dies on restart, set ACCOUNT_COOKIE_SECRET for more than one process
    app.state.account_secret = _configured(app.state.env, "ACCOUNT_COOKIE_SECRET") or secrets.token_urlsafe(32)
    username = _configured(app.state.env, "ADMIN_USERNAME")
    password = _configured(app.state.env, "ADMIN_PASSWORD")
    if username and password and not app.state.user_store.has_admin():
        bootstrap_admin(
            app.state.user_store,
            username=username,
            password=password,
            key_hash=mint_key_hash(),
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(metrics_router)
    app.include_router(search_router)
    app.include_router(ask_router)
    app.include_router(jobs_router)
    app.include_router(sessions_router)
    app.include_router(api_keys_router)
    app.include_router(users_router)
    app.include_router(admin_router)
    app.include_router(login_router)
    app.include_router(sources_router)
    app.include_router(desk_router)
    app.include_router(watchlist_router)
    return app
