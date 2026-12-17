"""Listing catalog. Published rows are the catalog. Unpublished rows stay on the owner."""

from src.agent.adapters.listing_store import SqliteListingStore
from src.agent.app.api import create_app
from src.agent.domain.listing import Listing
from src.agent.domain.ports import ListingStore
from tests.agent.memory_listing_store import MemoryListingStore


def _listing(broker: str, *, published: bool, listing_id: str) -> Listing:
    return Listing(
        id=listing_id,
        broker_id=broker,
        address="1 Main St",
        city="Austin",
        price=1_000_000.0,
        noi=80_000.0,
        cap_rate=0.08,
        size=12_000.0,
        as_of="2024-05-01",
        source_id="src-1",
        published=published,
    )


def _catalog_hides_unpublished(store: ListingStore) -> None:
    own = _listing("bea", published=False, listing_id="lst-bea")
    other = _listing("cy", published=False, listing_id="lst-cy")
    store.save_listing(own)
    store.save_listing(other)
    assert [row.id for row in store.catalog()] == []
    assert [row.id for row in store.for_broker("bea")] == ["lst-bea"]
    assert [row.id for row in store.for_broker("cy")] == ["lst-cy"]
    assert store.listing("lst-bea") == own

    store.save_listing(own.model_copy(update={"published": True}))
    assert [row.id for row in store.catalog()] == ["lst-bea"]
    assert [row.id for row in store.for_broker("bea")] == ["lst-bea"]
    assert "lst-bea" not in [row.id for row in store.for_broker("cy")]
    published = store.listing("lst-bea")
    assert published is not None
    assert published.published is True
    assert published.address == "1 Main St"
    assert published.city == "Austin"
    assert published.price == 1_000_000.0
    assert published.noi == 80_000.0
    assert published.cap_rate == 0.08
    assert published.size == 12_000.0
    assert published.as_of == "2024-05-01"
    assert published.source_id == "src-1"
    assert published.broker_id == "bea"


def test_memory_catalog_hides_unpublished_from_everyone_but_the_owner():
    store = MemoryListingStore()
    assert isinstance(store, ListingStore)
    _catalog_hides_unpublished(store)


def test_sqlite_catalog_hides_unpublished_from_everyone_but_the_owner(tmp_path):
    path = tmp_path / "listings.sqlite"
    _catalog_hides_unpublished(SqliteListingStore(path))
    reopened = SqliteListingStore(path)
    assert isinstance(reopened, ListingStore)
    assert [row.id for row in reopened.catalog()] == ["lst-bea"]
    assert [row.id for row in reopened.for_broker("bea")] == ["lst-bea"]
    assert [row.id for row in reopened.for_broker("cy")] == ["lst-cy"]


def test_app_wires_the_listing_store(tmp_path, monkeypatch):
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: object())
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "LISTING_DB": str(tmp_path / "listings.sqlite"),
        }
    )
    assert isinstance(app.state.listing_store, SqliteListingStore)
    assert isinstance(app.state.listing_store, ListingStore)
