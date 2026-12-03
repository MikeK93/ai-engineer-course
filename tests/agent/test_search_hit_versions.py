"""SearchHit carries version fields for conflict prompts (P6.7)."""

from src.agent.tools.search_corpus import _hit, format_hits
from src.contracts.search_hit import SearchHit


def test_hit_maps_version_fields_from_a_stub_chunk():
    hit = _hit(
        {
            "chunk_id": "pdfs__oam@addendum-1#3",
            "source": "oam.pdf",
            "section": "Redemption",
            "as_of": "2021-12-23",
            "text": "60 days notice",
            "version_of": "pdfs__oam",
            "replaces": "redemption instructions paragraph",
        }
    )
    assert hit.version_of == "pdfs__oam"
    assert hit.replaces == "redemption instructions paragraph"
    assert hit.as_of == "2021-12-23"


def test_missing_version_fields_are_omitted_from_json():
    hit = SearchHit(
        chunk_id="html__doc#0",
        source="doc.html",
        section="",
        as_of="2026-01-01",
        text="hello",
    )
    assert hit.version_of is None
    assert hit.replaces is None
    payload = format_hits([hit])
    assert "version_of" not in payload
    assert "replaces" not in payload
