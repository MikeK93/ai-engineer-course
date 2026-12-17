"""Watchlist. One investor-listing pair stays one row. Only an Investor can save or read."""

import uuid

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash
from src.agent.adapters.watchlist_store import SqliteWatchlistStore
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.app.api import create_app
from src.agent.domain.ports import WatchlistStore
from src.agent.domain.user import User
from src.agent.domain.watchlist import Watch
from tests.agent.memory_watchlist_store import MemoryWatchlistStore


def _boom(*_args, **_kwargs):
    raise AssertionError("remember")


def _pair(store: WatchlistStore) -> None:
    store.save("ada", "lst-1")
    store.save("ada", "lst-1")
    store.save("ada", "lst-2")
    store.save("bea", "lst-1")
    assert store.for_investor("ada") == [
        Watch(investor_id="ada", listing_id="lst-1"),
        Watch(investor_id="ada", listing_id="lst-2"),
    ]
    assert store.for_investor("bea") == [Watch(investor_id="bea", listing_id="lst-1")]
    assert store.for_investor("cy") == []


def test_memory_watchlist_keeps_one_row_per_pair():
    store = MemoryWatchlistStore()
    assert isinstance(store, WatchlistStore)
    _pair(store)
    store.remove("ada", "lst-1")
    store.remove("ada", "missing")
    assert store.for_investor("ada") == [Watch(investor_id="ada", listing_id="lst-2")]


def test_sqlite_watchlist_keeps_one_row_per_pair(tmp_path):
    path = tmp_path / "watchlist.sqlite"
    _pair(SqliteWatchlistStore(path))
    reopened = SqliteWatchlistStore(path)
    assert isinstance(reopened, WatchlistStore)
    assert reopened.for_investor("ada") == [
        Watch(investor_id="ada", listing_id="lst-1"),
        Watch(investor_id="ada", listing_id="lst-2"),
    ]
    reopened.remove("ada", "lst-1")
    reopened.remove("ada", "missing")
    assert reopened.for_investor("ada") == [Watch(investor_id="ada", listing_id="lst-2")]


def test_app_wires_the_watchlist_store(tmp_path, monkeypatch):
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: object())
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "WATCHLIST_DB": str(tmp_path / "watchlist.sqlite"),
        }
    )
    assert isinstance(app.state.watchlist_store, SqliteWatchlistStore)
    assert isinstance(app.state.watchlist_store, WatchlistStore)


def _sign(app, client, role: str) -> None:
    user_id = uuid.uuid4().hex
    app.state.user_store.save(
        User(
            id=user_id,
            username=f"{role.lower()}-{user_id[:8]}",
            password_salt="ab" * 16,
            password_hash="cd" * 32,
            role=role,
            key_hash=key_hash(user_id),
        )
    )
    client.cookies.set(ACCOUNT_COOKIE, seal(user_id, app.state.account_secret))


def test_only_an_investor_saves_and_two_saves_leave_one_row(tmp_path, monkeypatch):
    monkeypatch.setattr("src.agent.tools.remember.run_remember", _boom)
    monkeypatch.setattr("src.agent.core.memory.Memory.remember", _boom)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "USER_DB": str(tmp_path / "users.sqlite"),
            "WATCHLIST_DB": str(tmp_path / "watchlist.sqlite"),
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        }
    )
    body = {"listing_id": "lst-1"}

    with TestClient(app) as client:
        assert client.post("/watchlist", json=body).status_code == 403
        assert client.get("/watchlist").status_code == 403
        _sign(app, client, "Broker")
        assert client.post("/watchlist", json=body).status_code == 403
        assert client.get("/watchlist").status_code == 403
        _sign(app, client, "Admin")
        assert client.post("/watchlist", json=body).status_code == 403
        assert client.get("/watchlist").status_code == 403
        _sign(app, client, "Investor")
        assert client.post("/watchlist", json=body).status_code == 200
        assert client.post("/watchlist", json=body).status_code == 200
        assert client.get("/watchlist").json() == {"listing_ids": ["lst-1"]}
        assert client.delete("/watchlist/lst-1").status_code == 200
        assert client.get("/watchlist").json() == {"listing_ids": []}
        assert client.delete("/watchlist/lst-1").status_code == 200
