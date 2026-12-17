"""Schema columns on a listing, and ingest calling a fake extractor after the gate."""

import asyncio
import sqlite3
from datetime import datetime, timezone

import fakeredis

from src.agent.adapters.job_store import create, get
from src.agent.adapters.listing_schema import apply_schema, live_extract
from src.agent.adapters.listing_store import SqliteListingStore
from src.agent.app.job_runner import requeue_job, run_job
from src.agent.domain.listing import Listing, Source
from src.llm import LLMResult
from src.schema import (
    Condition,
    DealType,
    Location,
    Price,
    PropertySize,
    PropertyType,
    RealEstateListing,
    TotalPrice,
)

_CARD = """address: 1 Main St
city: Austin
price: 7
noi: 3
cap_rate: 0.2
size: 11
as_of: 2024-06-01
"""


def _extracted() -> RealEstateListing:
    return RealEstateListing(
        name="Pier Loft",
        deal_type=DealType.sale,
        type=PropertyType.office,
        type_other="loft",
        price=Price(per_sf=36.68),
        total_price=TotalPrice(amount=900000),
        size=PropertySize(sf=2200),
        condition=Condition.renovated,
        location=Location(
            city="Dallas",
            state="TX",
            zip="78701",
            street1="9 Other St",
            street2="Suite 2",
        ),
        amenities=["roof", "", "parking"],
        seller="Ada Broker",
    )


def test_schema_columns_round_trip_and_an_old_table_still_opens(tmp_path):
    path = tmp_path / "listings.sqlite"
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE listings (
            id TEXT PRIMARY KEY,
            broker_id TEXT NOT NULL,
            address TEXT NOT NULL,
            city TEXT NOT NULL,
            price REAL,
            noi REAL,
            cap_rate REAL,
            size REAL,
            as_of TEXT,
            source_id TEXT NOT NULL,
            published INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        "INSERT INTO listings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("old", "b", "1 Main St", "Austin", 7, 3, 0.2, 11, "2024-06-01", "s", 0),
    )
    conn.commit()
    conn.close()

    store = SqliteListingStore(path)
    old = store.listing("old")
    assert old == Listing(
        id="old",
        broker_id="b",
        address="1 Main St",
        city="Austin",
        price=7,
        noi=3,
        cap_rate=0.2,
        size=11,
        as_of="2024-06-01",
        source_id="s",
    )
    assert old.name is None
    assert old.deal_type is None
    assert old.property_type is None
    assert old.total_price is None
    assert old.size_sqft is None
    assert old.amenities is None
    assert old.seller is None

    fresh = Listing(
        id="new",
        broker_id="b",
        address="2 Side St",
        city="Dallas",
        price=4,
        noi=1,
        cap_rate=0.1,
        size=8,
        as_of="2024-07-01",
        source_id="s2",
        published=True,
        name="Pier",
        deal_type="sale",
        property_type="office",
        type_other="loft",
        total_price=900000,
        size_sqft=2200,
        condition="renovated",
        region="TX",
        postal_code="78701",
        amenities="roof, parking",
        seller="Ada",
    )
    store.save_listing(fresh)
    again = SqliteListingStore(path)
    assert again.listing("new") == fresh
    assert again.listing("old") == old
    assert [row.id for row in again.catalog()] == ["new"]
    assert [row.id for row in again.for_broker("b")] == ["new", "old"]


def test_apply_schema_fills_an_empty_card_and_leaves_a_published_row():
    extracted = _extracted()
    blank = Listing(id="1", broker_id="b", address=" ", city="", source_id="s")
    filled = apply_schema(blank, extracted, broker_id="b", source_id="s")
    assert filled.address == "9 Other St, Suite 2"
    assert filled.city == "Dallas"
    assert filled.price == 900000
    assert filled.total_price == 900000
    assert (filled.noi, filled.cap_rate, filled.size, filled.as_of) == (None, None, None, None)
    assert filled.size_sqft == 2200
    assert filled.published is False
    assert filled.name == "Pier Loft"
    assert filled.deal_type == "sale"
    assert filled.property_type == "office"
    assert filled.type_other == "loft"
    assert filled.condition == "renovated"
    assert filled.region == "TX"
    assert filled.postal_code == "78701"
    assert filled.amenities == "roof, parking"
    assert filled.seller == "Ada Broker"

    card = Listing(
        id="2",
        broker_id="b",
        address="1 Main St",
        city="Austin",
        price=7,
        noi=3,
        cap_rate=0.2,
        size=11,
        as_of="2024-06-01",
        source_id="s",
    )
    kept = apply_schema(card, extracted, broker_id="b", source_id="s")
    assert (kept.address, kept.city, kept.price, kept.noi, kept.cap_rate, kept.size, kept.as_of) == (
        "1 Main St",
        "Austin",
        7,
        3,
        0.2,
        11,
        "2024-06-01",
    )
    assert kept.size_sqft == 2200
    assert kept.property_type == "office"

    published = card.model_copy(update={"id": "pub", "published": True})
    assert apply_schema(published, extracted, broker_id="b", source_id="s") == published
    assert published.name is None


def test_live_extract_calls_the_course_completion(monkeypatch):
    captured: dict = {}

    def fake_complete(cfg, messages):
        captured["cfg"] = cfg
        captured["messages"] = messages
        return LLMResult(
            content=RealEstateListing(name="Pier", size=None).model_dump_json(),
            latency_s=0.0,
            prompt_tokens=1,
            completion_tokens=1,
            cost_usd=0.0,
        )

    monkeypatch.setattr("src.llm.complete", fake_complete)
    got = live_extract("zephyrloom warehouse")
    assert got.name == "Pier"
    assert "zephyrloom warehouse" in str(captured["messages"])
    assert captured["cfg"].input_mode == "text"


def test_ingest_stores_schema_after_the_gate_and_a_duplicate_refreshes_it(tmp_path, monkeypatch):
    order: list[str] = []
    gate_text = "Indexed offering text zephyrloom"

    def gate(*_args, **_kwargs):
        order.append("gate")
        if order.count("gate") == 1:
            return 1, None, gate_text
        return 0, "upload__src-1", gate_text

    def extract(text: str) -> RealEstateListing:
        order.append(text)
        return _extracted()

    monkeypatch.setattr("src.agent.app.job_runner.ingest_file", gate)
    monkeypatch.setattr("src.agent.app.job_runner._UPLOADS", tmp_path / "uploads")
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    db = tmp_path / "listings.sqlite"
    store = SqliteListingStore(db)
    published = Listing(
        id="old-pub",
        broker_id="broker-1",
        address="9 Pier St",
        city="Austin",
        price=100,
        noi=10,
        cap_rate=0.1,
        size=5,
        as_of="2024-01-01",
        source_id="old-src",
        published=True,
    )
    store.save_listing(published)
    published = store.listing("old-pub")
    store.save_source(
        Source(
            id="src-1",
            broker_id="broker-1",
            kind="file",
            locator="note.html",
            body=_CARD,
            submitted_at=datetime.now(timezone.utc),
        )
    )
    env = {"LISTING_DB": str(db)}

    async def body() -> None:
        first = await create(redis, kind="ingest", total=1, source_id="src-1")
        await run_job(redis, env, None, None, first["id"], extract)
        drafted = next(item for item in store.for_broker("broker-1") if item.id != "old-pub")
        assert (drafted.address, drafted.city, drafted.price) == ("1 Main St", "Austin", 7)
        store.save_source(
            Source(
                id="src-2",
                broker_id="broker-1",
                kind="file",
                locator="copy.html",
                body=_CARD,
                submitted_at=datetime.now(timezone.utc),
            )
        )
        second = await create(redis, kind="ingest", total=1, source_id="src-2")
        await run_job(redis, env, None, None, second["id"], extract)
        done = await get(redis, second["id"])
        assert done["result"]["already_stored"] is True
        rows = [
            row
            for row in store.for_broker("broker-1")
            if row.id != "old-pub"
        ]
        assert len(rows) == 1
        assert done["result"]["listing_ids"] == [rows[0].id]

    asyncio.run(body())
    assert order == ["gate", gate_text, "gate", gate_text]
    assert store.listing("old-pub") == published
    assert store.source("src-2") is None
    row = next(item for item in store.for_broker("broker-1") if item.id != "old-pub")
    assert row.published is False
    assert row.source_id == "src-1"
    assert (row.address, row.city, row.price, row.noi, row.cap_rate, row.size, row.as_of) == (
        "9 Other St, Suite 2",
        "Dallas",
        900000,
        3,
        0.2,
        11,
        "2024-06-01",
    )
    assert row.name == "Pier Loft"
    assert row.deal_type == "sale"
    assert row.property_type == "office"
    assert row.type_other == "loft"
    assert row.total_price == 900000
    assert row.size_sqft == 2200
    assert row.condition == "renovated"
    assert row.region == "TX"
    assert row.postal_code == "78701"
    assert row.amenities == "roof, parking"
    assert row.seller == "Ada Broker"
    assert [item.id for item in store.catalog()] == ["old-pub"]


def test_ingest_creates_the_listing_from_schema_when_the_card_text_has_none(tmp_path, monkeypatch):
    def gate(*_args, **_kwargs):
        return 1, None, "no labels zephyrloom"

    def extract(text: str) -> RealEstateListing:
        assert text == "no labels zephyrloom"
        return _extracted()

    monkeypatch.setattr("src.agent.app.job_runner.ingest_file", gate)
    monkeypatch.setattr("src.agent.app.job_runner._UPLOADS", tmp_path / "uploads")
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    db = tmp_path / "listings.sqlite"
    store = SqliteListingStore(db)
    store.save_source(
        Source(
            id="src-1",
            broker_id="broker-1",
            kind="file",
            locator="note.html",
            body="<p>no labels zephyrloom</p>",
            submitted_at=datetime.now(timezone.utc),
        )
    )

    async def body() -> None:
        job = await create(redis, kind="ingest", total=1, source_id="src-1")
        await run_job(redis, {"LISTING_DB": str(db)}, None, None, job["id"], extract)
        done = await get(redis, job["id"])
        assert done["status"] == "done"

    asyncio.run(body())
    rows = store.for_broker("broker-1")
    assert len(rows) == 1
    assert rows[0].published is False
    assert rows[0].address == "9 Other St, Suite 2"
    assert rows[0].city == "Dallas"
    assert rows[0].price == 900000
    assert (rows[0].noi, rows[0].cap_rate, rows[0].size, rows[0].as_of) == (None, None, None, None)
    assert rows[0].size_sqft == 2200
    assert store.catalog() == []


def test_reingest_upserts_extracted_fields_on_the_existing_listing(tmp_path, monkeypatch):
    """A corpus duplicate keeps one listing and replaces extracted values on that id.

    A hand-edited extracted field is overwritten. A field the extractor omits stays.
    NOI, cap rate, card size, and as-of stay. Published stays published.
    """
    calls = {"n": 0}

    def gate(*_args, **_kwargs):
        if calls["n"] == 0:
            return 1, None, "Indexed offering text zephyrloom"
        return 0, "upload__src-1", "Indexed offering text zephyrloom"

    def extract(_text: str) -> RealEstateListing:
        calls["n"] += 1
        if calls["n"] == 1:
            return _extracted()
        return RealEstateListing(
            name="Fresh Pier",
            deal_type=DealType.lease,
            type=PropertyType.retail,
            total_price=TotalPrice(amount=500000),
            size=PropertySize(sf=3300),
            location=Location(city="Houston", street1="50 New St"),
        )

    monkeypatch.setattr("src.agent.app.job_runner.ingest_file", gate)
    monkeypatch.setattr("src.agent.app.job_runner._UPLOADS", tmp_path / "uploads")
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    db = tmp_path / "listings.sqlite"
    store = SqliteListingStore(db)
    store.save_source(
        Source(
            id="src-1",
            broker_id="broker-1",
            kind="file",
            locator="note.html",
            body=_CARD,
            submitted_at=datetime.now(timezone.utc),
        )
    )
    env = {"LISTING_DB": str(db)}
    held: dict = {}

    async def body() -> None:
        first = await create(redis, kind="ingest", total=1, source_id="src-1")
        await run_job(redis, env, None, None, first["id"], extract)
        row = next(item for item in store.for_broker("broker-1"))
        held["id"] = row.id
        store.save_listing(
            row.model_copy(
                update={
                    "name": "Hand Name",
                    "price": 42,
                    "seller": "Ada Broker",
                    "published": True,
                }
            )
        )
        store.save_source(
            Source(
                id="src-2",
                broker_id="broker-1",
                kind="file",
                locator="copy.html",
                body=_CARD,
                submitted_at=datetime.now(timezone.utc),
            )
        )
        second = await create(redis, kind="ingest", total=1, source_id="src-2")
        await run_job(redis, env, None, None, second["id"], extract)
        done = await get(redis, second["id"])
        assert done["result"]["already_stored"] is True
        assert done["result"]["listing_ids"] == [held["id"]]

    asyncio.run(body())
    rows = store.for_broker("broker-1")
    assert [item.id for item in rows] == [held["id"]]
    updated = rows[0]
    assert store.source("src-2") is None
    assert updated.source_id == "src-1"
    assert updated.published is True
    assert updated.name == "Fresh Pier"
    assert updated.deal_type == "lease"
    assert updated.property_type == "retail"
    assert updated.price == 500000
    assert updated.total_price == 500000
    assert updated.size_sqft == 3300
    assert updated.address == "50 New St"
    assert updated.city == "Houston"
    assert updated.seller == "Ada Broker"
    assert updated.amenities == "roof, parking"
    assert updated.condition == "renovated"
    assert updated.type_other == "loft"
    assert updated.region == "TX"
    assert updated.postal_code == "78701"
    assert (updated.noi, updated.cap_rate, updated.size, updated.as_of) == (
        3,
        0.2,
        11,
        "2024-06-01",
    )
    assert [item.id for item in store.catalog()] == [updated.id]


def test_retry_of_a_done_ingest_upserts_the_existing_listing(tmp_path, monkeypatch):
    """Requeue of the same finished ingest replaces extracted fields on that listing.

    The corpus already holds the file, so the second pass adds no chunks and no
    second listing. A published row stays published. A field the extractor omits stays.
    """
    calls = {"n": 0}

    def gate(*_args, **_kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return 1, None, "Indexed offering text zephyrloom"
        return 0, "upload__src-1", "Indexed offering text zephyrloom"

    def extract(_text: str) -> RealEstateListing:
        if calls["n"] == 1:
            return _extracted()
        return RealEstateListing(
            name="Fresh Pier",
            deal_type=DealType.lease,
            type=PropertyType.retail,
            total_price=TotalPrice(amount=500000),
            size=PropertySize(sf=3300),
            location=Location(city="Houston", street1="50 New St"),
        )

    monkeypatch.setattr("src.agent.app.job_runner.ingest_file", gate)
    monkeypatch.setattr("src.agent.app.job_runner._UPLOADS", tmp_path / "uploads")
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    db = tmp_path / "listings.sqlite"
    store = SqliteListingStore(db)
    store.save_source(
        Source(
            id="src-1",
            broker_id="broker-1",
            kind="file",
            locator="gs10_document.html",
            body=_CARD,
            submitted_at=datetime.now(timezone.utc),
        )
    )
    env = {"LISTING_DB": str(db)}
    held: dict = {}

    async def body() -> None:
        job = await create(redis, kind="ingest", total=1, source_id="src-1")
        await run_job(redis, env, None, None, job["id"], extract)
        row = next(item for item in store.for_broker("broker-1"))
        held["id"] = row.id
        store.save_listing(
            row.model_copy(update={"name": "Hand Name", "seller": "Ada Broker", "published": True})
        )
        fresh = await requeue_job(redis, job["id"])
        assert fresh["status"] == "pending"
        assert fresh["result"] is None
        await run_job(redis, env, None, None, job["id"], extract)
        done = await get(redis, job["id"])
        assert done["status"] == "done"
        assert done["result"]["already_stored"] is True
        assert done["result"]["listing_ids"] == [held["id"]]

    asyncio.run(body())
    rows = store.for_broker("broker-1")
    assert [item.id for item in rows] == [held["id"]]
    assert store.source("src-1") is not None
    updated = rows[0]
    assert updated.published is True
    assert updated.source_id == "src-1"
    assert updated.name == "Fresh Pier"
    assert updated.deal_type == "lease"
    assert updated.property_type == "retail"
    assert updated.price == 500000
    assert updated.address == "50 New St"
    assert updated.city == "Houston"
    assert updated.seller == "Ada Broker"
    assert calls["n"] == 2
