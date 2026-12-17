"""The existing worker fetches a link once and extracts new unpublished listings."""

import base64
import json
import re
import uuid
import zlib
from datetime import datetime, timezone
from pathlib import Path

import fakeredis
import numpy as np
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash
from src.agent.adapters.job_store import get
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.app.api import create_app
from src.agent.app.job_runner import run_job
from src.agent.core.listings import accept_submission
from src.agent.domain.listing import Listing
from src.agent.domain.user import User

_CARD = """address: 1 Main St
city: Austin
price: 7
noi: 3
cap_rate: 0.2
size: 11
as_of: 2024-06-01
"""


def _sign_in(app, client, role: str) -> str:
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


def _app(tmp_path, monkeypatch, redis, **extra):
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    return create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "USER_DB": str(tmp_path / "users.sqlite"),
            "LISTING_DB": str(tmp_path / "listings.sqlite"),
            "API_KEY_BUDGET_USD": "10",
            "ACCOUNT_COOKIE_SECRET": "cookie-secret",
            **extra,
        }
    )


def _encode(texts):
    """Stand-in encoder so the ingest test never downloads a model."""
    out = []
    for text in texts:
        vector = np.zeros(32, dtype=np.float32)
        for word in re.findall(r"\w+", text.lower()):
            vector[zlib.crc32(word.encode()) % 32] += 1
        out.append((vector / (np.linalg.norm(vector) or 1)).tolist())
    return out


class _Embedder:
    def __init__(self, encode=None, *, cache=None, model=None, batch=None, log=None):
        self._encode = encode or _encode

    def embed_documents(self, texts):
        return self._encode(texts)

    def embed_query(self, query):
        return self._encode([query])[0]


def _offline_models(monkeypatch):
    monkeypatch.setattr("src.rag.embed.Embedder", _Embedder)
    monkeypatch.setattr("src.rag.retrieve.Embedder", _Embedder)
    monkeypatch.setattr("src.rag.tokens.count_tokens", lambda text: len(text))


def _pdf_bytes(text: str, dest: Path) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(dest)
    doc.close()
    return dest.read_bytes()


def test_failed_fetch_is_error_with_no_second_fetch(tmp_path, monkeypatch):
    fetches: list[object] = []

    def boom(*args, **kwargs):
        fetches.append(args)
        raise OSError("down")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app(tmp_path, monkeypatch, redis)

    with TestClient(app) as client:
        broker = _sign_in(app, client, "Broker")
        now = datetime.now(timezone.utc)
        for index in range(9):
            assert (
                accept_submission(
                    app.state.listing_store,
                    broker_id=broker,
                    kind="link",
                    locator=f"https://example.test/prior-{index}",
                    now=now,
                )
                is not None
            )
        created = client.post("/sources", json={"url": "https://example.test/missing.html"})
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        source_id = created.json()["source_id"]
        failed = client.portal.call(get, redis, job_id)
        assert failed["status"] == "error"
        assert failed["error"] == "down"
        assert len(fetches) == 1
        kept = app.state.listing_store.source(source_id)
        assert kept is not None and kept.body == ""

        client.portal.call(run_job, redis, app.state.env, app.state.llm, app.state.mcp, job_id)
        assert len(fetches) == 1
        assert client.portal.call(get, redis, job_id)["status"] == "error"

        rejected = client.post("/sources", json={"url": "https://example.test/eleventh.html"})
        assert rejected.status_code == 429
        assert len(app.state.listing_store.sources_for(broker)) == 10
        assert len(fetches) == 1


def test_extract_adds_a_new_unpublished_listing_without_changing_an_older_one(tmp_path, monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("fetched")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app(tmp_path, monkeypatch, redis)

    with TestClient(app) as client:
        broker = _sign_in(app, client, "Broker")
        store = app.state.listing_store
        published = Listing(
            id="old-pub",
            broker_id=broker,
            address="1 Main St",
            city="Austin",
            price=100.0,
            noi=10.0,
            cap_rate=0.1,
            size=5.0,
            as_of="2024-01-01",
            source_id="old-src",
            published=True,
        )
        hidden = published.model_copy(
            update={"id": "old-hidden", "price": 50.0, "published": False}
        )
        store.save_listing(published)
        store.save_listing(hidden)
        published = store.listing("old-pub")
        hidden = store.listing("old-hidden")

        created = client.post("/sources", json={"filename": "om.txt", "body": _CARD})
        assert created.status_code == 202
        source_id = created.json()["source_id"]
        job = client.portal.call(get, redis, created.json()["job_id"])
        assert job["status"] == "done"
        assert job["processed"] == 1
        source = store.source(source_id)
        assert source is not None and source.body == _CARD

        rows = store.for_broker(broker)
        assert len(rows) == 3
        fresh = next(row for row in rows if row.id not in {"old-pub", "old-hidden"})
        assert fresh.published is False
        assert fresh.broker_id == broker
        assert fresh.source_id == source_id
        assert fresh.address == "1 Main St"
        assert fresh.city == "Austin"
        assert (fresh.price, fresh.noi, fresh.cap_rate, fresh.size, fresh.as_of) == (
            7.0,
            3.0,
            0.2,
            11.0,
            "2024-06-01",
        )
        assert fresh.id not in {row.id for row in store.catalog()}
        assert {row.id for row in store.catalog()} == {"old-pub"}
        assert store.listing("old-pub") == published
        assert store.listing("old-hidden") == hidden


def test_successful_fetch_stores_the_body_once(tmp_path, monkeypatch):
    text = "address: 2 Side St\ncity: Dallas\nprice: 4\n"
    calls: list[object] = []

    class _Body:
        def read(self) -> bytes:
            return text.encode()

        def __enter__(self):
            return self

        def __exit__(self, *args) -> bool:
            return False

    def ok(*args, **kwargs):
        calls.append(args[0] if args else kwargs)
        return _Body()

    monkeypatch.setattr("urllib.request.urlopen", ok)
    _offline_models(monkeypatch)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app(
        tmp_path,
        monkeypatch,
        redis,
        CORPUS_INDEX_DIR=str(tmp_path / "index"),
        CORPUS_CHUNKS=str(tmp_path / "chunks.jsonl"),
    )

    with TestClient(app) as client:
        broker = _sign_in(app, client, "Broker")
        created = client.post("/sources", json={"url": "https://example.test/card.html"})
        assert created.status_code == 202
        source_id = created.json()["source_id"]
        source = app.state.listing_store.source(source_id)
        assert source is not None and source.body == text
        finished = client.portal.call(get, redis, created.json()["job_id"])
        assert finished["status"] == "done" and finished["processed"] == 1
        rows = app.state.listing_store.for_broker(broker)
        assert len(rows) == 1
        assert rows[0].published is False
        assert rows[0].source_id == source_id
        assert rows[0].city == "Dallas"
        assert rows[0].price == 4.0
        assert app.state.listing_store.catalog() == []
        client.portal.call(
            run_job, redis, app.state.env, app.state.llm, app.state.mcp, created.json()["job_id"]
        )
        assert len(calls) == 1
        assert len(app.state.listing_store.for_broker(broker)) == 1


def test_pdf_and_html_are_chunked_into_the_open_index(tmp_path, monkeypatch):
    """A dropped PDF and a fetched HTML page join the index a later search reads."""
    phrase = "Riverside warehouse asking price is 880000 dollars on Dock Street"
    html = (
        "<main><h1>Pier loft</h1><p>"
        "Unique token zephyrloom occupies the pier loft at 1200000 dollars."
        "</p></main>"
    )
    chunks_path = tmp_path / "chunks.jsonl"
    chunks_path.write_text(
        json.dumps(
            {
                "chunk_id": "kept#0",
                "doc_id": "kept",
                "text": "existing corpus sentence about maple",
                "embed_prefix": "Kept",
                "kind": "content",
                "doc_type": "listing",
                "as_of": "2024-01-01",
                "skip_candidate": False,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    index = tmp_path / "index"
    _offline_models(monkeypatch)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app(
        tmp_path,
        monkeypatch,
        redis,
        CORPUS_INDEX_DIR=str(index),
        CORPUS_CHUNKS=str(chunks_path),
    )
    pdf = base64.b64encode(_pdf_bytes(phrase, tmp_path / "made.pdf")).decode("ascii")

    with TestClient(app) as client:
        _sign_in(app, client, "Broker")
        created = client.post("/sources", json={"filename": "deck.pdf", "body": pdf})
        assert created.status_code == 202
        source_id = created.json()["source_id"]
        job = client.portal.call(get, redis, created.json()["job_id"])
        assert job["status"] == "done", job.get("error")
        stored = chunks_path.read_text(encoding="utf-8")
        assert phrase in stored
        assert "existing corpus sentence about maple" in stored
        written = Path(__file__).resolve().parents[2] / "output" / "sources" / f"{source_id}.pdf"
        assert written.read_bytes().startswith(b"%PDF")

        from src.rag.config import IndexPaths
        from src.rag.rerank import Reranker
        from src.rag.retrieve import load_retriever

        retriever = load_retriever(
            IndexPaths(index=index, chunks=chunks_path, embedding_cache=tmp_path / "unused.sqlite"),
            embedder=_Embedder(),
            reranker=Reranker(score=lambda pairs: [0.0] * len(pairs)),
            log=lambda _message: None,
        )
        try:

            class _Body:
                def read(self) -> bytes:
                    return html.encode()

                def __enter__(self):
                    return self

                def __exit__(self, *args) -> bool:
                    return False

            monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: _Body())
            linked = client.post("/sources", json={"url": "https://example.test/pier.html"})
            assert linked.status_code == 202
            second = client.portal.call(get, redis, linked.json()["job_id"])
            assert second["status"] == "done", second.get("error")
            hits = retriever.search("zephyrloom", "bm25", k=5)
            assert any("zephyrloom" in hit.chunk["text"] for hit in hits)
        finally:
            retriever.close()


def _row(chunk_id: str, text: str) -> dict:
    return {
        "chunk_id": chunk_id,
        "doc_id": chunk_id.split("#", 1)[0],
        "text": text,
        "embed_prefix": "Upload",
        "kind": "content",
        "doc_type": "listing",
        "as_of": "2024-06-01",
        "skip_candidate": False,
        "source": "uploads/note.pdf",
        "title": "Note",
        "section": "Overview",
    }


def test_an_open_index_searches_a_pdf_the_job_just_added(tmp_path, monkeypatch):
    """Search uses the index that is already open. The job upserts into that client."""
    phrase = "Riverside warehouse asking price is 880000 dollars on Dock Street"
    chunks_path = tmp_path / "chunks.jsonl"
    index = tmp_path / "index"
    seed = _row("kept#0", "existing corpus sentence about maple")
    chunks_path.write_text(json.dumps(seed) + "\n", encoding="utf-8")
    _offline_models(monkeypatch)
    monkeypatch.setattr(
        "src.rag.rerank.cross_encoder_scorer",
        lambda model=None: (lambda pairs: [0.0] * len(pairs)),
    )
    from src.corpus_mcp.index_backend import IndexBackend
    from src.rag.index import open_client, upsert_chunks

    client_q = open_client(index)
    try:
        upsert_chunks([seed], _Embedder(), client_q)
    finally:
        client_q.close()
    backend = IndexBackend(index, chunks=chunks_path)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app(
        tmp_path,
        monkeypatch,
        redis,
        CORPUS_INDEX_DIR=str(index),
        CORPUS_CHUNKS=str(chunks_path),
    )
    pdf = base64.b64encode(_pdf_bytes(phrase, tmp_path / "made.pdf")).decode("ascii")
    try:
        with TestClient(app) as client:
            _sign_in(app, client, "Broker")
            created = client.post("/sources", json={"filename": "deck.pdf", "body": pdf})
            assert created.status_code == 202
            job = client.portal.call(get, redis, created.json()["job_id"])
            assert job["status"] == "done", job.get("error")
            hits = backend.search("880000", 5, doc_types=None, as_of_min=None)
            assert any("880000" in hit.text for hit in hits)
            assert "maple" in chunks_path.read_text(encoding="utf-8")
    finally:
        backend._retriever.close()


def test_search_upserts_chunks_written_while_the_index_was_open(tmp_path, monkeypatch):
    """A chunks file updated by another process is upserted on the next search."""
    chunks_path = tmp_path / "chunks.jsonl"
    index = tmp_path / "index"
    seed = _row("kept#0", "existing corpus sentence about maple")
    chunks_path.write_text(json.dumps(seed) + "\n", encoding="utf-8")
    _offline_models(monkeypatch)
    monkeypatch.setattr(
        "src.rag.rerank.cross_encoder_scorer",
        lambda model=None: (lambda pairs: [0.0] * len(pairs)),
    )
    from src.corpus_mcp.index_backend import IndexBackend
    from src.rag.index import open_client, upsert_chunks

    client_q = open_client(index)
    try:
        upsert_chunks([seed], _Embedder(), client_q)
    finally:
        client_q.close()
    backend = IndexBackend(index, chunks=chunks_path)
    try:
        extra = _row("upload__new#0", "Unique token zephyrloom occupies the pier loft")
        with chunks_path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(extra) + "\n")
        hits = backend.search("zephyrloom", 5, doc_types=None, as_of_min=None)
        assert any("zephyrloom" in hit.text for hit in hits)
    finally:
        backend._retriever.close()


def _doc_ids(path: Path) -> set[str]:
    return {
        json.loads(line)["doc_id"]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def test_the_same_normalized_text_is_a_noop(tmp_path, monkeypatch):
    """A second drop writes no chunks. It still confirms a listing for this account."""
    phrase = "Riverside warehouse asking price is 880000 dollars on Dock Street"
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app_for_index(tmp_path, monkeypatch, redis)
    pdf = base64.b64encode(_pdf_bytes(phrase, tmp_path / "made.pdf")).decode("ascii")
    html = "<p>address: 1 Main St\ncity: Austin\nUnique token zephyrloom pier loft</p>"

    class _Body:
        def read(self) -> bytes:
            return html.encode()

        def __enter__(self):
            return self

        def __exit__(self, *args) -> bool:
            return False

    with TestClient(app) as client:
        _sign_in(app, client, "Broker")
        first = client.post("/sources", json={"filename": "deck.pdf", "body": pdf})
        assert first.status_code == 202
        first_id = first.json()["source_id"]
        chunks = tmp_path / "chunks.jsonl"
        assert _doc_ids(chunks) == {f"upload__{first_id}"}

        second = client.post("/sources", json={"filename": "copy.pdf", "body": pdf})
        assert second.status_code == 202
        second_id = second.json()["source_id"]
        job = client.get(f"/jobs/{second.json()['job_id']}").json()
        assert job["result"]["already_stored"] is True
        assert job["source"]["kind"] == "file"
        assert job["source"]["locator"] == "copy.pdf"
        assert job["source"]["viewable"] is True
        assert datetime.fromisoformat(job["created"]).tzinfo is not None
        assert datetime.fromisoformat(job["finished"]).tzinfo is not None
        opened = client.get(f"/jobs/{second.json()['job_id']}/source")
        assert opened.status_code == 200
        assert opened.content.startswith(b"%PDF")
        listed = client.get("/desk/jobs").json()["jobs"]
        row = next(item for item in listed if item["id"] == second.json()["job_id"])
        assert row["created"] == job["created"]
        assert row["finished"] == job["finished"]
        assert _doc_ids(chunks) == {f"upload__{first_id}"}
        assert app.state.listing_store.source(second_id) is None
        assert app.state.listing_store.source(first_id) is not None
        broker_id = app.state.listing_store.source(first_id).broker_id
        ids = job["result"]["listing_ids"]
        assert len(ids) == 1
        confirmed = app.state.listing_store.listing(ids[0])
        assert confirmed.broker_id == broker_id
        assert confirmed.source_id == first_id
        assert confirmed.published is False
        assert (confirmed.address, confirmed.city) == ("", "")
        assert job["result"]["missing"] == ["address", "city"]
        assert all(
            item.source_id != second_id
            for item in app.state.listing_store.for_broker(broker_id)
        )

        monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: _Body())
        linked = client.post("/sources", json={"url": "https://example.test/pier.html"})
        assert linked.status_code == 202
        link_id = linked.json()["source_id"]
        assert any(row.source_id == link_id for row in app.state.listing_store.for_broker(
            app.state.listing_store.source(link_id).broker_id
        ))
        again = client.post("/sources", json={"url": "https://example.test/pier.html"})
        assert again.json()["job_id"]
        repeat = client.get(f"/jobs/{again.json()['job_id']}").json()
        assert repeat["result"]["already_stored"] is True
        held = next(
            row
            for row in app.state.listing_store.for_broker(
                app.state.listing_store.source(link_id).broker_id
            )
            if row.source_id == link_id
        )
        assert repeat["result"]["listing_ids"] == [held.id]
        assert repeat["source"]["kind"] == "link"
        assert repeat["source"]["locator"] == "https://example.test/pier.html"
        assert repeat["source"]["viewable"] is True
        assert datetime.fromisoformat(repeat["created"]).tzinfo is not None
        assert datetime.fromisoformat(repeat["finished"]).tzinfo is not None
        assert app.state.listing_store.source(again.json()["source_id"]) is None
        assert sum(1 for row in app.state.listing_store.for_broker(
            app.state.listing_store.source(link_id).broker_id
        ) if row.source_id == link_id) == 1


def test_a_duplicate_keeps_this_brokers_listing_when_they_had_none(tmp_path, monkeypatch):
    """A second broker, and a second drop of a card PDF, can publish the kept listing."""
    html = "address: 9 Pier St\ncity: Austin\nUnique token zephyrloom pier loft\n"
    pdf_text = _CARD + "Unique token zephyrloom card loft\n"

    class _Body:
        def read(self) -> bytes:
            return html.encode()

        def __enter__(self):
            return self

        def __exit__(self, *args) -> bool:
            return False

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: _Body())
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app_for_index(tmp_path, monkeypatch, redis)
    pdf = base64.b64encode(_pdf_bytes(pdf_text, tmp_path / "card.pdf")).decode("ascii")

    with TestClient(app) as client:
        _sign_in(app, client, "Broker")
        first = client.post("/sources", json={"url": "https://example.test/pier.html"})
        assert first.status_code == 202
        first_id = first.json()["source_id"]
        store = app.state.listing_store
        owner = store.source(first_id).broker_id
        original = next(row for row in store.for_broker(owner) if row.source_id == first_id)
        assert original.published is False

        _sign_in(app, client, "Broker")
        second = client.post("/sources", json={"url": "https://example.test/pier.html"})
        assert second.status_code == 202
        second_id = second.json()["source_id"]
        job = client.get(f"/jobs/{second.json()['job_id']}").json()
        assert job["result"]["already_stored"] is True
        kept_owner = store.source(second_id).broker_id
        kept = [row for row in store.for_broker(kept_owner) if row.source_id == second_id]
        assert len(kept) == 1 and kept[0].published is False
        assert kept[0].address == "9 Pier St"
        assert job["result"]["listing_ids"] == [kept[0].id]
        assert store.listing(original.id).published is False
        published = client.post(f"/desk/listings/{kept[0].id}/publish")
        assert published.status_code == 200
        assert published.json()["published"] is True
        assert _doc_ids(tmp_path / "chunks.jsonl") == {f"upload__{first_id}"}

        again = client.post("/sources", json={"url": "https://example.test/pier.html"})
        repeat = client.get(f"/jobs/{again.json()['job_id']}").json()
        assert repeat["result"]["listing_ids"] == [kept[0].id]
        assert store.source(again.json()["source_id"]) is None
        assert [row.id for row in store.for_broker(kept_owner)] == [kept[0].id]

        uploaded = client.post("/sources", json={"filename": "card.pdf", "body": pdf})
        assert uploaded.status_code == 202
        card_source = uploaded.json()["source_id"]
        assert store.source(card_source) is not None
        cards = [row for row in store.for_broker(kept_owner) if row.source_id == card_source]
        assert len(cards) == 1
        assert cards[0].published is False
        assert (cards[0].address, cards[0].city, cards[0].price) == ("1 Main St", "Austin", 7.0)
        assert {row.id for row in store.for_broker(kept_owner)} == {kept[0].id, cards[0].id}
        copy = client.post("/sources", json={"filename": "card-copy.pdf", "body": pdf})
        copied = client.get(f"/jobs/{copy.json()['job_id']}").json()
        assert copied["result"]["already_stored"] is True
        assert copied["result"]["listing_ids"] == [cards[0].id]
        assert store.source(copy.json()["source_id"]) is None
        third = client.post("/sources", json={"filename": "card-again.pdf", "body": pdf})
        third_job = client.get(f"/jobs/{third.json()['job_id']}").json()
        assert third_job["result"]["listing_ids"] == [cards[0].id]
        assert store.source(third.json()["source_id"]) is None


def test_a_new_pdf_keeps_the_listing_from_its_text(tmp_path, monkeypatch):
    """Card fields live in the text layer. The upload bytes are not the card."""
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app_for_index(tmp_path, monkeypatch, redis)
    pdf = base64.b64encode(_pdf_bytes(_CARD, tmp_path / "card.pdf")).decode("ascii")

    with TestClient(app) as client:
        broker = _sign_in(app, client, "Broker")
        created = client.post("/sources", json={"filename": "card.pdf", "body": pdf})
        assert created.status_code == 202
        source_id = created.json()["source_id"]
        job = client.get(f"/jobs/{created.json()['job_id']}").json()
        assert job["status"] == "done", job.get("error")
        assert not (job.get("result") or {}).get("already_stored")
        rows = [
            row
            for row in app.state.listing_store.for_broker(broker)
            if row.source_id == source_id
        ]
        assert len(rows) == 1
        assert rows[0].published is False
        assert (rows[0].address, rows[0].city, rows[0].price) == ("1 Main St", "Austin", 7.0)


def test_already_stored_reports_another_accounts_listing(tmp_path, monkeypatch):
    """The same text does not take a listing another account already holds."""
    phrase = "Riverside warehouse asking price is 880000 dollars on Dock Street"
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app_for_index(tmp_path, monkeypatch, redis)
    pdf = base64.b64encode(_pdf_bytes(phrase, tmp_path / "note.pdf")).decode("ascii")

    with TestClient(app) as client:
        owner = _sign_in(app, client, "Broker")
        first = client.post("/sources", json={"filename": "note.pdf", "body": pdf})
        assert first.status_code == 202
        source_id = first.json()["source_id"]
        store = app.state.listing_store
        store.save_listing(
            Listing(
                id="held-1",
                broker_id=owner,
                address="9 Pier St",
                city="Austin",
                source_id=source_id,
            )
        )

        other = _sign_in(app, client, "Admin")
        second = client.post("/sources", json={"filename": "note-copy.pdf", "body": pdf})
        assert second.status_code == 202
        job = client.get(f"/jobs/{second.json()['job_id']}").json()
        assert job["result"]["already_stored"] is True
        assert job["result"]["held_by_other"] is True
        ids = job["result"]["listing_ids"]
        assert len(ids) == 1 and ids != ["held-1"]
        own = store.listing(ids[0])
        assert own.broker_id == other
        assert (own.address, own.city) == ("", "")
        assert store.listing("held-1").broker_id == owner
        assert store.listing("held-1").address == "9 Pier St"
        assert store.source(source_id) is not None


def test_already_stored_keeps_the_head_office_without_reindexing(tmp_path, monkeypatch):
    """Corpus text names the head office. A second drop does not embed again."""
    text = (
        "Date: April 11, 2025\n"
        "Head office: PO Box 39009 RPO James Bay, Victoria, British Columbia V8V 4X8\n"
        "Price per security: The price per security is determined by the Trustee.\n"
    )
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app_for_index(tmp_path, monkeypatch, redis)
    pdf = base64.b64encode(_pdf_bytes(text, tmp_path / "om.pdf")).decode("ascii")

    with TestClient(app) as client:
        broker = _sign_in(app, client, "Admin")
        first = client.post("/sources", json={"filename": "om.pdf", "body": pdf})
        assert first.status_code == 202
        first_id = first.json()["source_id"]
        chunks = tmp_path / "chunks.jsonl"
        assert _doc_ids(chunks) == {f"upload__{first_id}"}
        assert app.state.listing_store.for_broker(broker) == []

        second = client.post("/sources", json={"filename": "om-copy.pdf", "body": pdf})
        assert second.status_code == 202
        job = client.get(f"/jobs/{second.json()['job_id']}").json()
        assert job["result"]["already_stored"] is True
        assert _doc_ids(chunks) == {f"upload__{first_id}"}
        ids = job["result"]["listing_ids"]
        assert len(ids) == 1
        row = app.state.listing_store.listing(ids[0])
        assert row.broker_id == broker
        assert row.published is False
        assert row.address == "PO Box 39009 RPO James Bay, Victoria, British Columbia V8V 4X8"
        assert row.city == "Victoria"
        assert row.as_of == "April 11, 2025"
        assert row.price is None
        assert "missing" not in job["result"]
        published = client.post(f"/desk/listings/{row.id}/publish")
        assert published.status_code == 200
        assert published.json()["published"] is True

        third = client.post("/sources", json={"filename": "om-again.pdf", "body": pdf})
        repeat = client.get(f"/jobs/{third.json()['job_id']}").json()
        assert repeat["result"]["listing_ids"] == [row.id]
        assert _doc_ids(chunks) == {f"upload__{first_id}"}
        assert [item.id for item in app.state.listing_store.for_broker(broker)] == [row.id]


def test_changed_text_for_the_same_locator_is_a_new_version(tmp_path, monkeypatch):
    """A new body of the same filename is indexed and points at the first document."""
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app_for_index(tmp_path, monkeypatch, redis)
    first_pdf = base64.b64encode(
        _pdf_bytes("Riverside warehouse asking price is 880000 dollars", tmp_path / "a.pdf")
    ).decode("ascii")
    second_pdf = base64.b64encode(
        _pdf_bytes(
            "Riverside warehouse asking price is 910000 dollars after the renovation",
            tmp_path / "b.pdf",
        )
    ).decode("ascii")

    with TestClient(app) as client:
        _sign_in(app, client, "Broker")
        first = client.post("/sources", json={"filename": "deck.pdf", "body": first_pdf})
        second = client.post("/sources", json={"filename": "deck.pdf", "body": second_pdf})
        assert first.status_code == second.status_code == 202
        root = f"upload__{first.json()['source_id']}"
        new_id = f"upload__{second.json()['source_id']}"
        rows = [
            json.loads(line)
            for line in (tmp_path / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        fresh = [row for row in rows if row["doc_id"] == new_id]
        assert fresh
        assert all(row["version_of"] == root for row in fresh)
        assert any(row["doc_id"] == root for row in rows)
        assert app.state.listing_store.source(second.json()["source_id"]) is not None


def test_a_locked_index_still_stores_the_chunk_file(tmp_path, monkeypatch):
    """When this process cannot open Qdrant, the job keeps the new chunks and finishes."""
    phrase = "Riverside warehouse asking price is 880000 dollars on Dock Street"
    chunks_path = tmp_path / "chunks.jsonl"
    index = tmp_path / "index"
    chunks_path.write_text(json.dumps(_row("kept#0", "existing corpus sentence about maple")) + "\n", encoding="utf-8")
    _offline_models(monkeypatch)
    from src.rag.index import open_client

    holder = open_client(index)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app(
        tmp_path,
        monkeypatch,
        redis,
        CORPUS_INDEX_DIR=str(index),
        CORPUS_CHUNKS=str(chunks_path),
    )
    pdf = base64.b64encode(_pdf_bytes(phrase, tmp_path / "made.pdf")).decode("ascii")
    try:
        with TestClient(app) as client:
            _sign_in(app, client, "Broker")
            created = client.post("/sources", json={"filename": "deck.pdf", "body": pdf})
            assert created.status_code == 202
            job = client.portal.call(get, redis, created.json()["job_id"])
            assert job["status"] == "done", job.get("error")
            stored = chunks_path.read_text(encoding="utf-8")
            assert phrase in stored
            assert "maple" in stored
    finally:
        holder.close()


def _image_pdf(dest: Path) -> bytes:
    """A one-page scan: an image and no text layer."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), 1)
    pix.clear_with(180)
    page.insert_image(pymupdf.Rect(72, 72, 180, 180), pixmap=pix)
    doc.save(dest)
    doc.close()
    return dest.read_bytes()


def _blank_pdf(dest: Path) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    doc.new_page()
    doc.save(dest)
    doc.close()
    return dest.read_bytes()


def _app_for_index(tmp_path, monkeypatch, redis):
    _offline_models(monkeypatch)
    return _app(
        tmp_path,
        monkeypatch,
        redis,
        CORPUS_INDEX_DIR=str(tmp_path / "index"),
        CORPUS_CHUNKS=str(tmp_path / "chunks.jsonl"),
    )


def test_a_scanned_pdf_needs_ocr_then_the_ocr_job_indexes_it(tmp_path, monkeypatch):
    """No text layer stops ingest as OCR-required. The OCR job calls `run_ocr`, then chunk and upsert."""
    import src.rag.ocr as ocr_mod

    phrase = "Scanned page recovered by OCR mentions zephyrloom warehouse at 770000 dollars"
    calls: list[dict] = []
    real = ocr_mod.run_ocr

    def engine(pdf, pages):
        for number in pages:
            yield number, phrase

    def wrapped(**kwargs):
        calls.append(kwargs)
        return real(**{**kwargs, "engine": engine, "log": lambda _message: None})

    monkeypatch.setattr(ocr_mod, "run_ocr", wrapped)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app_for_index(tmp_path, monkeypatch, redis)
    pdf = base64.b64encode(_image_pdf(tmp_path / "scan.pdf")).decode("ascii")

    with TestClient(app) as client:
        _sign_in(app, client, "Broker")
        created = client.post("/sources", json={"filename": "scan.pdf", "body": pdf})
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        source_id = created.json()["source_id"]
        assert calls == []
        detail = client.get(f"/jobs/{job_id}")
        assert detail.status_code == 200
        body = detail.json()
        assert body["status"] == "needs_ocr"
        assert body["kind"] == "ingest"
        assert body["id"] == job_id
        assert body["source_id"] == source_id
        assert body["error"] in (None, "")
        assert body["result"]["ocr_required"] is True
        assert body["result"]["pages"] == [1]
        assert "no extractable text" not in json.dumps(body)

        started = client.post(f"/jobs/{job_id}/ocr")
        assert started.status_code == 202
        ocr_id = started.json()["job_id"]
        assert ocr_id != job_id
        assert len(calls) == 1
        ocr_job = client.get(f"/jobs/{ocr_id}").json()
        assert ocr_job["status"] == "done", ocr_job.get("error")
        assert ocr_job["kind"] == "ocr"
        assert ocr_job["source_id"] == source_id
        stored = (tmp_path / "chunks.jsonl").read_text(encoding="utf-8")
        assert phrase in stored
        finished = client.get(f"/jobs/{job_id}").json()
        assert finished["status"] == "done"


def test_ocr_failure_is_the_routine_error_and_a_blank_pdf_stays_an_error(tmp_path, monkeypatch):
    import src.rag.ocr as ocr_mod

    def wrapped(**kwargs):
        raise RuntimeError("ocr engine broke")

    monkeypatch.setattr(ocr_mod, "run_ocr", wrapped)
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    app = _app_for_index(tmp_path, monkeypatch, redis)
    scan = base64.b64encode(_image_pdf(tmp_path / "scan.pdf")).decode("ascii")
    blank = base64.b64encode(_blank_pdf(tmp_path / "blank.pdf")).decode("ascii")

    with TestClient(app) as client:
        _sign_in(app, client, "Broker")
        created = client.post("/sources", json={"filename": "scan.pdf", "body": scan})
        job_id = created.json()["job_id"]
        assert client.get(f"/jobs/{job_id}").json()["status"] == "needs_ocr"
        started = client.post(f"/jobs/{job_id}/ocr")
        assert started.status_code == 202
        failed = client.get(f"/jobs/{started.json()['job_id']}").json()
        assert failed["status"] == "error"
        assert failed["error"] == "ocr engine broke"
        still = client.get(f"/jobs/{job_id}").json()
        assert still["status"] == "needs_ocr"
        assert still["error"] == "ocr engine broke"

        other = client.post("/sources", json={"filename": "blank.pdf", "body": blank})
        blank_job = client.get(f"/jobs/{other.json()['job_id']}").json()
        assert blank_job["status"] == "error"
        assert blank_job["error"] == "no extractable text"
        refused = client.post(f"/jobs/{other.json()['job_id']}/ocr")
        assert refused.status_code == 404
