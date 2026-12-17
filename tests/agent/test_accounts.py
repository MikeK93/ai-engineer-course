"""Startup Admin and admin-created users. The raw key is not returned."""

from datetime import datetime, timezone

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.app.api import create_app
from src.agent.core.passwords import hash_password, password_ok
from src.agent.domain.user import User


def _env(tmp_path, **extra: str) -> dict[str, str]:
    env = {
        "REDIS_URL": "redis://example/0",
        "USER_DB": str(tmp_path / "users.sqlite"),
        "API_KEY_DB": str(tmp_path / "keys.sqlite"),
        "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        "API_ADMIN_TOKEN": "admin-token",
        "ADMIN_USERNAME": "root",
        "ADMIN_PASSWORD": "root-secret",
        "API_KEY_BUDGET_USD": "10",
        "API_RATE_LIMIT": "60",
        "API_RATE_WINDOW_SECONDS": "60",
        "ACCOUNT_COOKIE_SECRET": "cookie-secret",
    }
    env.update(extra)
    return env


def _redis(monkeypatch):
    client = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: client)
    return client


def test_startup_admin_is_not_the_ownerless_seed(tmp_path, monkeypatch):
    _redis(monkeypatch)
    path = tmp_path / "users.sqlite"
    salt, digest = hash_password("ada-secret")
    from src.agent.adapters.user_store import SqliteUserStore

    SqliteUserStore(path).save(
        User(
            id="ada-id",
            username="ada",
            password_salt=salt,
            password_hash=digest,
            role="Investor",
            key_hash="a" * 64,
        )
    )
    app = create_app(environ=_env(tmp_path))
    with TestClient(app):
        admin = app.state.user_store.by_username("root")
        assert admin is not None and admin.role == "Admin"
        seed = key_hash("admin-token")
        assert admin.key_hash != seed
        assert len(admin.key_hash) == 64
        assert app.state.key_store.contains(seed)
        assert app.state.key_store.owner(seed) is None
        text = path.read_bytes().decode("utf-8", errors="ignore")
        assert "root-secret" not in text
        assert "admin-token" not in text
        assert seed not in text
    again = create_app(
        environ=_env(tmp_path, ADMIN_USERNAME="other", ADMIN_PASSWORD="other-secret")
    )
    assert again.state.user_store.by_username("other") is None
    kept = again.state.user_store.by_username("root")
    assert kept is not None and kept.id == admin.id
    assert password_ok(kept, "root-secret") is True
    assert password_ok(kept, "other-secret") is False
    placeholder = create_app(
        environ=_env(
            tmp_path,
            USER_DB=str(tmp_path / "placeholder.sqlite"),
            ADMIN_USERNAME="<REPLACE_ME>",
            ADMIN_PASSWORD="<REPLACE_ME>",
        )
    )
    assert placeholder.state.user_store.has_admin() is False


def test_admin_create_hides_the_key_and_meters_the_stored_digest(tmp_path, monkeypatch):
    redis = _redis(monkeypatch)
    app = create_app(environ=_env(tmp_path))

    async def keys() -> list[str]:
        found = []
        async for key in redis.scan_iter(match="*"):
            found.append(key)
        return found

    with TestClient(app) as client:
        admin = app.state.user_store.by_username("root")
        assert admin is not None
        client.cookies.set(ACCOUNT_COOKIE, seal(admin.id, app.state.account_secret))
        created = client.post(
            "/users",
            json={"username": "ada", "password": "ada-secret", "role": "Investor"},
        )
        assert created.status_code == 200
        assert created.json() == {"username": "ada", "role": "Investor"}
        assert "key" not in created.json()
        ada = app.state.user_store.by_username("ada")
        assert ada is not None and ada.role == "Investor"
        assert ada.key_hash not in created.text
        assert "ada-secret" not in created.text
        taken = client.post(
            "/users",
            json={"username": "ada", "password": "other-secret", "role": "Broker"},
        )
        assert taken.status_code == 409
        broker = client.post(
            "/users",
            json={"username": "bea", "password": "bea-secret", "role": "Broker"},
        )
        assert broker.json() == {"username": "bea", "role": "Broker"}
        bea = app.state.user_store.by_username("bea")
        assert bea is not None
        client.cookies.set(ACCOUNT_COOKIE, seal(bea.id, app.state.account_secret))
        denied = client.post(
            "/users",
            json={"username": "cy", "password": "cy-secret", "role": "Investor"},
        )
        assert denied.status_code == 403
        assert app.state.user_store.by_username("cy") is None
        day = datetime.now(timezone.utc).date().isoformat()
        budget_key = f"budget:browser:{ada.id}:{day}"
        assert budget_key not in client.portal.call(keys)
        client.cookies.set(ACCOUNT_COOKIE, seal(ada.id, app.state.account_secret))
        seen = client.get("/sessions")
        assert seen.status_code == 200
        stored = client.portal.call(keys)
        assert budget_key in stored
        assert any(key.startswith(f"rate:{ada.key_hash}:") for key in stored)
