"""Plain-language catalog filters. Named fields only. No model call."""

from src.agent.core.catalog_filters import catalog_filters, filters_from_completion


def _as_map(value):
    if value is None:
        return None
    return value.model_dump(exclude_none=True)


def test_a_price_and_a_city_are_the_only_filters():
    assert _as_map(catalog_filters("offices price $1,500,000 city Austin")) == {
        "price": 1500000.0,
        "city": "Austin",
    }
    assert _as_map(catalog_filters("looking near the river")) == {}


def test_the_other_named_fields():
    assert _as_map(catalog_filters(
        "noi 80000 cap rate 0.08 size 12000 as of 2024-05-01 address 1 Main St"
    )) == {
        "noi": 80000.0,
        "cap_rate": 0.08,
        "size": 12000.0,
        "as_of": "2024-05-01",
        "address": "1 Main St",
    }


def test_model_json_keeps_known_fields_and_drops_the_rest():
    assert _as_map(filters_from_completion(
        '{"city": " Austin ", "price": 1, "noi": 2, "cap_rate": 0.08, "size": 3, '
        '"as_of": "2024-05-01", "address": "1 Main St", "note": "chatter"}'
    )) == {
        "price": 1.0,
        "noi": 2.0,
        "cap_rate": 0.08,
        "size": 3.0,
        "as_of": "2024-05-01",
        "address": "1 Main St",
        "city": "Austin",
    }
    assert _as_map(filters_from_completion('{"city": 1, "price": "9", "flag": true}')) == {}


def test_invalid_model_json_is_not_a_filter_map():
    assert filters_from_completion("Sure, Austin") is None
    assert filters_from_completion("[1]") is None
    assert filters_from_completion(None) is None
    assert filters_from_completion("  ") is None


def test_ingest_field_words_and_numeric_aliases():
    assert _as_map(catalog_filters(
        "name River Tower deal type sale property type office "
        "total price $2,000,000 size sqft 45000 region Texas "
        "postal code 78701 seller Acme amenities pool condition renovated"
    )) == {
        "name": "River Tower",
        "deal_type": "sale",
        "property_type": "office",
        "total_price": 2_000_000.0,
        "size_sqft": 45000.0,
        "region": "Texas",
        "postal_code": "78701",
        "seller": "Acme",
        "amenities": "pool",
        "condition": "renovated",
    }


def test_vocabulary_values_without_field_words():
    assert _as_map(catalog_filters("office for sale in Texas")) == {
        "property_type": "office",
        "deal_type": "sale",
        "region": "Texas",
    }


def test_total_price_does_not_set_price():
    assert _as_map(catalog_filters("total price $500,000")) == {"total_price": 500_000.0}


def test_model_json_keeps_ingest_fields():
    assert _as_map(filters_from_completion(
        '{"property_type": "office", "deal_type": "sale", "region": "Texas", '
        '"total_price": 2, "size_sqft": 3, "amenities": "pool", "extra": 1}'
    )) == {
        "property_type": "office",
        "deal_type": "sale",
        "region": "Texas",
        "total_price": 2.0,
        "size_sqft": 3.0,
        "amenities": "pool",
    }


def test_under_2m_is_max_price_not_an_exact_price():
    for phrase in (
        "under $2M",
        "under 2M",
        "Under 2 million",
        "$2M max",
        "at most $2M",
        "max price 2000000",
    ):
        got = catalog_filters(phrase)
        assert got.max_price == 2_000_000, phrase
        assert got.price is None, phrase
        assert got.min_price is None, phrase
        assert got.max_size is None, phrase


def test_above_and_at_least_are_min_price():
    for phrase in ("above $2M", "at least $2M", "over 2 million"):
        got = catalog_filters(phrase)
        assert got.min_price == 2_000_000, phrase
        assert got.max_price is None, phrase
        assert got.price is None, phrase


def test_price_is_525000_stays_an_exact_price():
    """A stated price with no bound word stays equality, not a min/max pair."""
    got = catalog_filters("price is 525000")
    assert got.price == 525_000
    assert got.min_price is None
    assert got.max_price is None


def test_under_without_a_number_sets_no_bound():
    got = catalog_filters("under the bridge")
    assert got.price is None
    assert got.max_price is None
    assert got.max_size is None
    assert got.max_cap_rate is None
    assert catalog_filters("under construction").condition == "under_construction"
    assert catalog_filters("under construction").max_price is None


def test_cap_rate_bounds_are_stored_ratios():
    low = catalog_filters("under 6%")
    assert low.max_cap_rate == 0.06
    assert low.cap_rate is None
    assert low.max_price is None
    high = catalog_filters("cap rate at least 8%")
    assert high.min_cap_rate == 0.08
    assert high.cap_rate is None
    assert catalog_filters("min cap rate 8%").min_cap_rate == 0.08
    assert catalog_filters("cap rate 6%+").min_cap_rate == 0.06
    assert catalog_filters("cap rate 6%+").cap_rate is None
    assert catalog_filters("cap rate 8%").cap_rate == 0.08
    assert catalog_filters("cap rate 0.08").cap_rate == 0.08


def test_size_and_other_numeric_fields_take_bounds():
    assert catalog_filters("over 5000 sq ft").min_size == 5_000
    assert catalog_filters("under 10000").max_size == 10_000
    assert catalog_filters("min size 12000").min_size == 12_000
    noi = catalog_filters("noi under 80000")
    assert noi.max_noi == 80_000
    assert noi.noi is None
    total = catalog_filters("total price at most $2M")
    assert total.max_total_price == 2_000_000
    assert total.price is None
    assert total.max_price is None
    sqft = catalog_filters("size sqft over 5000")
    assert sqft.min_size_sqft == 5_000
    assert sqft.min_size is None


def test_city_stays_exact_beside_a_price_bound():
    got = catalog_filters("city Austin under $2M")
    assert got.city == "Austin"
    assert got.max_price == 2_000_000
    assert got.price is None


def test_model_json_keeps_bounds_and_drops_unknown_keys():
    got = filters_from_completion(
        '{"max_price": 2000000, "min_cap_rate": 0.08, "min_size": 5000, "note": "x"}'
    )
    assert got.max_price == 2_000_000
    assert got.min_cap_rate == 0.08
    assert got.min_size == 5_000
    assert got.model_dump(exclude_none=True) == {
        "max_price": 2_000_000.0,
        "min_cap_rate": 0.08,
        "min_size": 5_000.0,
    }


def test_optional_listing_attributes_match_via_getattr():
    from types import SimpleNamespace

    from src.agent.core.search import _matches
    from src.agent.domain.catalog_filter import CatalogFilter

    row = SimpleNamespace(
        property_type="office",
        deal_type="sale",
        region="Texas",
        amenities=["pool", "gym"],
    )
    assert _matches(
        row,
        CatalogFilter(
            property_type="office",
            deal_type="sale",
            region="texas",
            amenities="pool",
        ),
    )
    assert not _matches(row, CatalogFilter(amenities="spa"))
