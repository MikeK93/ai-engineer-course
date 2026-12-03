"""Evidence bag and extract_evidence (evidence-backed critic)."""

from pydantic import BaseModel, ConfigDict, RootModel

from src.agent.core.evidence import extract_evidence
from src.agent.domain.evidence import Evidence
from src.agent.tools.search_corpus import SearchHit, SearchHits, format_hits


class _NotHits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: int


class _LooseHits(RootModel[list[dict]]):
    """Accepts dicts so a missing chunk_id yields empty evidence via extract."""


def test_merge_assigns_s_labels_in_order():
    first = Evidence(chunk_ids=frozenset({"a"}), order=("a",))
    second = Evidence(chunk_ids=frozenset({"b", "c"}), order=("b", "c"))
    merged = Evidence().merge(first).merge(second)
    assert merged.chunk_ids == frozenset({"a", "b", "c"})
    assert merged.labels == {"S1": "a", "S2": "b", "S3": "c"}
    assert merged.order == ("a", "b", "c")
    assert merged.searched is True


def test_merge_skips_duplicate_ids():
    base = Evidence(chunk_ids=frozenset({"a"}), labels={"S1": "a"}, order=("a",))
    again = Evidence(chunk_ids=frozenset({"a", "b"}), order=("a", "b"))
    merged = base.merge(again)
    assert merged.labels == {"S1": "a", "S2": "b"}


def test_extract_evidence_from_search_hits():
    hit = SearchHit(
        chunk_id="html__doc#0",
        source="doc.html",
        section="",
        as_of="2026-01-01",
        text="price",
    )
    got = extract_evidence(format_hits([hit]), SearchHits)
    assert got is not None
    assert got.chunk_ids == frozenset({"html__doc#0"})
    assert got.order == ("html__doc#0",)


def test_extract_evidence_rejects_bad_json():
    assert extract_evidence("not-json", SearchHits) is None


def test_extract_evidence_rejects_wrong_model():
    assert extract_evidence('{"value": 1}', SearchHits) is None
    assert extract_evidence(format_hits([]), _NotHits) is None


def test_extract_evidence_returns_none_when_no_chunk_ids():
    assert extract_evidence("[]", _LooseHits) is None
    assert extract_evidence('[{"text": "x"}]', _LooseHits) is None
