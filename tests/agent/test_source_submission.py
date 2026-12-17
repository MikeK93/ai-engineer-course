"""A broker submits a file or a link. The eleventh since UTC midnight creates nothing."""

import ast
import uuid
from datetime import datetime, timezone
from pathlib import Path

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash
from src.agent.adapters.job_queue import InlineJobQueue
from src.agent.adapters.job_store import get
from src.agent.adapters.listing_store import SqliteListingStore
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.app.api import create_app
from src.agent.core.listings import accept_submission
from src.agent.domain.user import User
from tests.agent.memory_listing_store import MemoryListingStore

_ROOT = Path(__file__).resolve().parents[2]


def _params(path: Path, name: str) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            args = list(node.args.args) + list(node.args.kwonlyargs)
            return [arg.arg for arg in args]
    raise AssertionError(name)


def test_ingest_chunk_and_index_take_no_broker():
    rag = _ROOT / "src" / "rag"
    assert "broker" not in _params(rag / "ingest.py", "ingest")
    assert "broker" not in _params(rag / "chunk.py", "chunk_corpus")
    assert "broker" not in _params(rag / "index.py", "build_index")
    text = "".join(
        (rag / name).read_text(encoding="utf-8") for name in ("ingest.py", "chunk.py", "index.py")
    )
    assert "unpublished" not in text
    assert "ListingStore" not in text


def _cap(store) -> None:
    yesterday = datetime(2026, 12, 14, 23, 59, tzinfo=timezone.utc)
    today = datetime(2026, 12, 15, 0, 1, tzinfo=timezone.utc)
    for index in range(10):
        saved = accept_submission(
            store,
            broker_id="bea",
            kind="link",
            locator=f"https://example.test/old-{index}",
            now=yesterday,
        )
        assert saved is not None
    for index in range(10):
        saved = accept_submission(
            store,
            broker_id="bea",
            kind="file",
            locator=f"today-{index}.txt",
            now=today,
        )
        assert saved is not None
    assert (
        accept_submission(
            store,
            broker_id="bea",
            kind="link",
            locator="https://example.test/eleventh",
            now=today,
        )
        is None
    )
    assert len(store.sources_for("bea")) == 20
    other = accept_submission(
        store,
        broker_id="cy",
        kind="link",
        locator="https://example.test/cy",
        now=today,
    )
    assert other is not None and other.broker_id == "cy"


def test_cap_is_per_broker_since_utc_midnight(tmp_path):
    _cap(MemoryListingStore())
    _cap(SqliteListingStore(tmp_path / "listings.sqlite"))


def _account(app, client, role: str) -> str:
    user_id = uuid.uuid4().hex
    app.state.user_store.save(
        User(
            id=user_id,
            username=f"{role}-{user_id[:8]}",
            password_salt="ab" * 16,
            password_hash="cd" * 32,
            role=role,
            key_hash=key_hash(user_id),
        )
    )
    client.cookies.set(ACCOUNT_COOKIE, seal(user_id, app.state.account_secret))
    return user_id


def test_eleventh_submission_creates_no_job_and_the_api_does_not_fetch(tmp_path, monkeypatch):
    fetches: list[str] = []

    def boom(*args, **kwargs):
        fetches.append(str(args))
        raise OSError("fetched")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "USER_DB": str(tmp_path / "users.sqlite"),
            "LISTING_DB": str(tmp_path / "listings.sqlite"),
            "API_KEY_BUDGET_USD": "10",
            "ACCOUNT_COOKIE_SECRET": "cookie-secret",
        }
    )
    enqueued: list[str] = []

    async def record(job_id: str) -> None:
        enqueued.append(job_id)

    async def job_ids() -> list[str]:
        found = []
        async for key in redis.scan_iter(match="job:*"):
            found.append(key)
        return found

    with TestClient(app) as client:
        app.state.job_queue = InlineJobQueue(record)
        investor = _account(app, client, "Investor")
        refused = client.post("/sources", json={"url": "https://example.test/a.html"})
        assert refused.status_code == 403
        assert app.state.listing_store.sources_for(investor) == []
        assert client.portal.call(job_ids) == []

        broker = _account(app, client, "Broker")
        link = client.post("/sources", json={"url": "https://example.test/a.html"})
        assert link.status_code == 202
        link_body = link.json()
        stored_link = client.portal.call(get, redis, link_body["job_id"])
        source = app.state.listing_store.source(link_body["source_id"])
        assert source is not None
        assert source.kind == "link"
        assert source.locator == "https://example.test/a.html"
        assert source.body == ""
        assert source.broker_id == broker
        assert stored_link["kind"] == "ingest"
        assert stored_link["source_id"] == source.id
        assert stored_link["upload"] is None
        assert stored_link["started_by"] == broker
        assert stored_link["started_by_name"] == f"Broker-{broker[:8]}"
        assert stored_link["questions"] == []

        uploaded = client.post(
            "/sources",
            json={"filename": "om.txt", "body": "address: 1 Main St\ncity: Austin\n"},
        )
        assert uploaded.status_code == 202
        file_body = uploaded.json()
        stored_file = client.portal.call(get, redis, file_body["job_id"])
        file_source = app.state.listing_store.source(file_body["source_id"])
        assert file_source is not None and file_source.kind == "file"
        assert file_source.body == ""
        assert stored_file["upload"] == "address: 1 Main St\ncity: Austin\n"
        assert enqueued == [link_body["job_id"], file_body["job_id"]]

        now = datetime.now(timezone.utc)
        for index in range(8):
            assert (
                accept_submission(
                    app.state.listing_store,
                    broker_id=broker,
                    kind="link",
                    locator=f"https://example.test/more-{index}",
                    now=now,
                )
                is not None
            )
        before_sources = {row.id for row in app.state.listing_store.sources_for(broker)}
        before_jobs = client.portal.call(job_ids)
        rejected = client.post("/sources", json={"url": "https://example.test/eleventh.html"})
        assert rejected.status_code == 429
        assert rejected.json() == {"error": "submission cap"}
        assert {row.id for row in app.state.listing_store.sources_for(broker)} == before_sources
        assert client.portal.call(job_ids) == before_jobs
        assert enqueued == [link_body["job_id"], file_body["job_id"]]
        assert fetches == []


def test_admin_submission_is_that_admin(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "USER_DB": str(tmp_path / "users.sqlite"),
            "LISTING_DB": str(tmp_path / "listings.sqlite"),
            "API_KEY_BUDGET_USD": "10",
            "ACCOUNT_COOKIE_SECRET": "cookie-secret",
        }
    )
    enqueued: list[str] = []

    async def record(job_id: str) -> None:
        enqueued.append(job_id)

    with TestClient(app) as client:
        app.state.job_queue = InlineJobQueue(record)
        admin = _account(app, client, "Admin")
        created = client.post(
            "/sources",
            json={"filename": "note.txt", "body": "address: 1 Main St\ncity: Austin\n"},
        )
        assert created.status_code == 202
        body = created.json()
        source = app.state.listing_store.source(body["source_id"])
        assert source is not None
        assert source.broker_id == admin
        assert source.kind == "file"
        stored = client.portal.call(get, redis, body["job_id"])
        assert stored["started_by"] == admin
        assert stored["started_by_name"] == f"Admin-{admin[:8]}"
        assert stored["kind"] == "ingest"
        assert stored["upload"] == "address: 1 Main St\ncity: Austin\n"
        assert enqueued == [body["job_id"]]
        listed = client.get("/sources")
        assert listed.status_code == 200
        assert listed.json()["sources"][0]["id"] == source.id
        assert listed.json()["sources"][0]["listing_count"] == 0
        assert client.delete(f"/sources/{source.id}").status_code == 200
        assert app.state.listing_store.source(source.id) is None
