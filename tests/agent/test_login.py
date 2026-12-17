"""Form sign-in. The cookie selects the account and is not the API key."""

from datetime import datetime, timezone

import fakeredis
from fastapi.testclient import TestClient
from starlette.requests import Request

from src.agent.adapters.api_keys import key_hash
from src.agent.app.account_cookie import ACCOUNT_COOKIE
from src.agent.app.api import create_app
from src.agent.app.http.utils.deps import product_role, role_of


def _env(tmp_path) -> dict[str, str]:
    return {
        "REDIS_URL": "redis://example/0",
        "USER_DB": str(tmp_path / "users.sqlite"),
        "API_KEY_DB": str(tmp_path / "keys.sqlite"),
        "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        "API_ADMIN_TOKEN": "admin-token",
        "ADMIN_USERNAME": "root",
        "ADMIN_PASSWORD": "root-secret",
        "API_KEY_BUDGET_USD": "10",
        "ACCOUNT_COOKIE_SECRET": "cookie-secret",
    }


def _request(app, cookie: str | None = None) -> Request:
    headers = []
    if cookie is not None:
        headers.append((b"cookie", f"{ACCOUNT_COOKIE}={cookie}".encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": headers,
        "client": ("test", 50000),
        "server": ("test", 80),
        "app": app,
    }
    return Request(scope)


def test_admin_and_broker_sign_in_without_a_raw_key(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(environ=_env(tmp_path))

    async def keys() -> list[str]:
        found = []
        async for key in redis.scan_iter(match="*"):
            found.append(key)
        return found

    with TestClient(app) as client:
        admin_in = client.post("/login", data={"username": "root", "password": "root-secret"})
        assert admin_in.status_code == 200
        assert admin_in.json() == {"username": "root", "role": "Admin"}
        admin = app.state.user_store.by_username("root")
        assert admin is not None
        admin_cookie = admin_in.headers.get("set-cookie", "")
        assert "httponly" in admin_cookie.lower()
        assert admin.key_hash not in admin_cookie
        assert "root-secret" not in admin_cookie
        broker = client.post(
            "/users",
            json={"username": "bea", "password": "bea-secret", "role": "Broker"},
        )
        investor = client.post(
            "/users",
            json={"username": "ada", "password": "ada-secret", "role": "Investor"},
        )
        assert broker.json() == {"username": "bea", "role": "Broker"}
        assert investor.json() == {"username": "ada", "role": "Investor"}
        assert "key" not in broker.json() and "key" not in investor.json()

        client.cookies.clear()
        broker_in = client.post("/login", data={"username": "bea", "password": "bea-secret"})
        assert broker_in.status_code == 200
        assert broker_in.json() == {"username": "bea", "role": "Broker"}
        bea = app.state.user_store.by_username("bea")
        ada = app.state.user_store.by_username("ada")
        assert bea is not None and ada is not None
        broker_cookie = broker_in.headers.get("set-cookie", "")
        assert bea.key_hash not in broker_cookie
        assert "bea-secret" not in broker_cookie
        assert bea.key_hash not in broker_in.text
        day = datetime.now(timezone.utc).date().isoformat()
        budget_key = f"budget:browser:{bea.id}:{day}"
        assert budget_key not in client.portal.call(keys)
        assert client.get("/sessions").status_code == 200
        stored = client.portal.call(keys)
        assert budget_key in stored
        assert any(key.startswith(f"rate:{bea.key_hash}:") for key in stored)
        assert client.post(
            "/users",
            json={"username": "cy", "password": "cy-secret", "role": "Investor"},
        ).status_code == 403

        request = _request(app)
        assert role_of(request, key_hash("admin-token")) == "admin"
        assert role_of(request, bea.key_hash) == "user"
        assert product_role(request) == "Guest"
        assert product_role(_request(app, client.cookies.get(ACCOUNT_COOKIE))) == "Broker"
        client.cookies.clear()
        assert client.post("/login", data={"username": "root", "password": "nope"}).status_code == 401
        assert client.cookies.get(ACCOUNT_COOKIE) is None
        assert product_role(_request(app, seal_cookie(app, ada.id))) == "Investor"
        assert product_role(_request(app, seal_cookie(app, admin.id))) == "Admin"


def seal_cookie(app, user_id: str) -> str:
    from src.agent.app.account_cookie import seal

    return seal(user_id, app.state.account_secret)
