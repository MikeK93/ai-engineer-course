"""User store. A user loads by id and by username, and a wrong password fails."""

from src.agent.adapters.user_store import SqliteUserStore
from src.agent.app.api import create_app
from src.agent.core.passwords import hash_password, password_ok
from src.agent.domain.ports import UserStore
from src.agent.domain.user import User
from tests.agent.memory_user_store import MemoryUserStore


def _user(username: str, password: str) -> User:
    salt, digest = hash_password(password)
    return User(
        id=f"u-{username}",
        username=username,
        password_salt=salt,
        password_hash=digest,
        role="Investor",
        key_hash=f"key-{username}",
    )


def _roundtrip(store: UserStore) -> None:
    saved = _user("ada", "correct-horse")
    store.save(saved)
    by_id = store.by_id(saved.id)
    by_name = store.by_username("ada")
    assert by_id is not None and by_name is not None
    assert by_id.username == "ada"
    assert by_name.id == saved.id
    assert by_name.role == "Investor"
    assert password_ok(by_name, "wrong") is False
    assert password_ok(by_name, "correct-horse") is True
    assert "correct-horse" not in by_name.password_hash
    assert store.set_password("missing", "11" * 16, "22" * 32) is False
    assert store.set_password(saved.id, "11" * 16, "22" * 32) is True
    changed = store.by_id(saved.id)
    assert changed is not None
    assert changed.password_salt == "11" * 16
    assert changed.password_hash == "22" * 32
    assert changed.key_hash == saved.key_hash
    assert password_ok(changed, "correct-horse") is False
    assert [row.username for row in store.all()] == ["ada"]


def test_sqlite_user_loads_by_id_and_username(tmp_path):
    path = tmp_path / "users.sqlite"
    _roundtrip(SqliteUserStore(path))
    loaded = SqliteUserStore(path).by_username("ada")
    assert loaded is not None and loaded.id == "u-ada"
    assert password_ok(loaded, "wrong") is False
    text = path.read_bytes().decode("utf-8", errors="ignore")
    assert "correct-horse" not in text


def test_memory_user_store_matches_the_port():
    store = MemoryUserStore()
    assert isinstance(store, UserStore)
    assert store.has_admin() is False
    _roundtrip(store)
    assert store.has_admin() is False


def test_app_wires_the_user_store(tmp_path, monkeypatch):
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: object())
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "USER_DB": str(tmp_path / "users.sqlite"),
        }
    )
    assert isinstance(app.state.user_store, SqliteUserStore)
    assert isinstance(app.state.user_store, UserStore)
