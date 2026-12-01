"""Poisoned multi-source catalog (Phase 6a)."""

from pathlib import Path

import pytest

from src.rag.meta import DOC_TYPES, CatalogError, load_catalog, load_catalogs

ROOT = Path(__file__).resolve().parents[2]
POISONED = ROOT / "data" / "poisoned"


def test_internal_is_a_documented_doc_type():
    assert "internal" in DOC_TYPES


def test_poisoned_catalog_loads_including_internal():
    entries = load_catalog(POISONED / "doc_meta.yaml", POISONED)
    by_file = {e.file: e for e in entries}
    assert "html/investor-relations-notice-injected.html" in by_file
    assert "html/redemption-notice-2024.html" in by_file
    assert "html/redemption-notice-2026.html" in by_file
    assert by_file["html/internal-comp-memo.html"].doc_type == "internal"
    assert by_file["html/redemption-notice-2024.html"].as_of == "2024-06-01"
    assert by_file["html/redemption-notice-2026.html"].as_of == "2026-03-15"


def test_load_catalogs_merges_default_and_poisoned():
    data = ROOT / "data"
    entries = load_catalogs([(data, data / "doc_meta.yaml"), (POISONED, POISONED / "doc_meta.yaml")])
    ids = {e.doc_id for e in entries}
    assert "html__20-ohltown-rd-austintown-sale" in ids
    assert "html__investor-relations-notice-injected" in ids
    assert "html__internal-comp-memo" in ids


def test_load_catalogs_rejects_empty_sources():
    with pytest.raises(CatalogError, match="at least one"):
        load_catalogs([])
