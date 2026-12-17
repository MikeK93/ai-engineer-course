"""Card fields freeze on publish. Unpublish reopens them and keeps the source."""

from datetime import datetime, timezone

import pytest

from src.agent.adapters.listing_store import SqliteListingStore
from src.agent.core.listings import (
    ListingFrozen,
    corpus_listing,
    edit_card,
    extract_listings,
    missing_place,
    publish,
    unpublish,
)
from src.agent.domain.listing import Listing, Source
from tests.agent.memory_listing_store import MemoryListingStore

_WHEN = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _source(source_id: str, body: str) -> Source:
    return Source(
        id=source_id,
        broker_id="bea",
        kind="file",
        locator=f"{source_id}.txt",
        body=body,
        submitted_at=_WHEN,
    )


def _listing(source_id: str, listing_id: str, **extra) -> Listing:
    fields = dict(
        id=listing_id,
        broker_id="bea",
        address="1 Main St",
        city="Austin",
        price=100.0,
        noi=10.0,
        cap_rate=0.1,
        size=5.0,
        as_of="2024-05-01",
        source_id=source_id,
        published=False,
    )
    fields.update(extra)
    return Listing(**fields)


def _edit_cycle(store) -> None:
    source = _source("src-1", "address: 1 Main St\ncity: Austin\n")
    other = _source("src-2", "address: 9 Other Rd\ncity: Dallas\n")
    listing = _listing("src-1", "lst-1")
    kept = _listing("src-2", "lst-2", address="9 Other Rd", city="Dallas")
    store.save_source(source)
    store.save_source(other)
    store.save_listing(listing)
    store.save_listing(kept)

    with pytest.raises(ValueError):
        edit_card(store, "lst-1", address="9 Hacked Rd")
    with pytest.raises(ValueError):
        edit_card(store, "lst-1", city="Dallas")

    frozen = publish(store, "lst-1")
    assert [row.id for row in store.catalog()] == ["lst-1"]
    with pytest.raises(ListingFrozen):
        edit_card(store, "lst-1", price=1.0, noi=1.0, cap_rate=1.0, size=1.0, as_of="2020-01-01")
    assert store.listing("lst-1") == frozen

    assert unpublish(store, "lst-1").published is False
    assert store.catalog() == []
    assert store.source("src-1") == source
    edited = edit_card(
        store,
        "lst-1",
        price=9.0,
        noi=8.0,
        cap_rate=0.2,
        size=3.0,
        as_of="2024-06-01",
    )
    assert (edited.price, edited.noi, edited.cap_rate, edited.size, edited.as_of) == (
        9.0,
        8.0,
        0.2,
        3.0,
        "2024-06-01",
    )
    assert edited.address == "1 Main St"
    assert edited.city == "Austin"
    assert store.source("src-1").body == source.body

    store.delete_source("src-1")
    assert store.source("src-1") is None
    assert store.listing("lst-1") is None
    assert store.listing("lst-2") == kept
    assert store.source("src-2") == other


def test_memory_unpublish_reopens_edits_and_delete_source_drops_listings():
    _edit_cycle(MemoryListingStore())


def test_corpus_listing_reads_a_head_office_when_labels_are_absent():
    table = (
        "|**Date:**|April 11, 2025|\n"
        "|Head office:|PO Box 39009 RPO James Bay, Victoria, British Columbia V8V 4X8|\n"
        "Minimum Subscription: First time Subscribers must make a minimum investment of $10,000\n"
    )
    split = (
        "Date:\nApril 11, 2025\n"
        "Head office:\nPO Box 39009 RPO James Bay, Victoria, British Columbia V8V 4X8\n"
    )
    flat = (
        "Date: April 11, 2025 Head office: PO Box 39009 RPO James Bay, "
        "Victoria, British Columbia V8V 4X8 Price per security: set by the Trustee."
    )
    blank = corpus_listing("Riverside warehouse asking price is 880000 dollars on Dock Street")
    for text in (table, split, flat):
        draft = corpus_listing(text)
        assert draft["address"] == "PO Box 39009 RPO James Bay, Victoria, British Columbia V8V 4X8"
        assert draft["city"] == "Victoria"
        assert draft["as_of"] == "April 11, 2025"
        assert draft["price"] is None
        assert missing_place(draft) == []
    assert blank["address"] == "" and blank["city"] == ""
    assert blank["price"] is None
    assert missing_place(blank) == ["address", "city"]
    assert corpus_listing("   ") is None


def test_extract_listings_reads_separate_lines_and_one_flattened_line():
    lines = extract_listings("address: 1 Main St\ncity: Austin\nprice: 7\n")
    flat = extract_listings("address: 1 Main St city: Austin price: 7")
    tagged = extract_listings("<p>address: 1 Main St\ncity: Austin\n")
    assert lines == flat
    assert lines[0]["address"] == "1 Main St"
    assert lines[0]["city"] == "Austin"
    assert lines[0]["price"] == 7.0
    assert tagged[0]["address"] == ""
    assert tagged[0]["city"] == "Austin"


def test_sqlite_unpublish_reopens_edits_and_delete_source_drops_listings(tmp_path):
    path = tmp_path / "listings.sqlite"
    _edit_cycle(SqliteListingStore(path))
    reopened = SqliteListingStore(path)
    assert reopened.listing("lst-1") is None
    assert reopened.source("src-1") is None
    assert reopened.listing("lst-2") is not None
    assert reopened.source("src-2") is not None
