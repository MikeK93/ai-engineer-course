"""Plain-language catalog filters. Named fields only. No model call."""

from src.agent.core.catalog_filters import catalog_filters, filters_from_completion


def test_a_price_and_a_city_are_the_only_filters():
    assert catalog_filters("offices price $1,500,000 city Austin") == {
        "price": 1500000.0,
        "city": "Austin",
    }
    assert catalog_filters("looking near the river") == {}


def test_the_other_named_fields():
    assert catalog_filters(
        "noi 80000 cap rate 0.08 size 12000 as of 2024-05-01 address 1 Main St"
    ) == {
        "noi": 80000.0,
        "cap_rate": 0.08,
        "size": 12000.0,
        "as_of": "2024-05-01",
        "address": "1 Main St",
    }


def test_model_json_keeps_known_fields_and_drops_the_rest():
    assert filters_from_completion(
        '{"city": " Austin ", "price": 1, "noi": 2, "cap_rate": 0.08, "size": 3, '
        '"as_of": "2024-05-01", "address": "1 Main St", "note": "chatter"}'
    ) == {
        "price": 1.0,
        "noi": 2.0,
        "cap_rate": 0.08,
        "size": 3.0,
        "as_of": "2024-05-01",
        "address": "1 Main St",
        "city": "Austin",
    }
    assert filters_from_completion('{"city": 1, "price": "9", "flag": true}') == {}


def test_invalid_model_json_is_not_a_filter_map():
    assert filters_from_completion("Sure, Austin") is None
    assert filters_from_completion("[1]") is None
    assert filters_from_completion(None) is None
    assert filters_from_completion("  ") is None


def test_ingest_field_words_and_numeric_aliases():
    assert catalog_filters(
        "name River Tower deal type sale property type office "
        "total price $2,000,000 size sqft 45000 region Texas "
        "postal code 78701 seller Acme amenities pool condition renovated"
    ) == {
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
    assert catalog_filters("office for sale in Texas") == {
        "property_type": "office",
        "deal_type": "sale",
        "region": "Texas",
    }


def test_total_price_does_not_set_price():
    assert catalog_filters("total price $500,000") == {"total_price": 500_000.0}


def test_model_json_keeps_ingest_fields():
    assert filters_from_completion(
        '{"property_type": "office", "deal_type": "sale", "region": "Texas", '
        '"total_price": 2, "size_sqft": 3, "amenities": "pool", "extra": 1}'
    ) == {
        "property_type": "office",
        "deal_type": "sale",
        "region": "Texas",
        "total_price": 2.0,
        "size_sqft": 3.0,
        "amenities": "pool",
    }


def test_optional_listing_attributes_match_via_getattr():
    from types import SimpleNamespace

    from src.agent.core.search import _matches

    row = SimpleNamespace(
        property_type="office",
        deal_type="sale",
        region="Texas",
        amenities=["pool", "gym"],
    )
    assert _matches(
        row,
        {
            "property_type": "office",
            "deal_type": "sale",
            "region": "texas",
            "amenities": "pool",
        },
    )
    assert not _matches(row, {"amenities": "spa"})
