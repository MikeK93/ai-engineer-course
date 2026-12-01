"""Tools-layer local ToolPort. A stub search stands in for the corpus."""

import ast
import json
from pathlib import Path

import pytest

from src.agent.domain.ports import ToolPort
from src.agent.tools.local_tools import LocalTools
from src.agent.tools.search_corpus import SearchHit, format_hits, search_corpus

_HITS = [
    SearchHit(
        chunk_id="html__doc#0",
        source="om.pdf",
        section="Summary",
        as_of="2024-01-01",
        text="Rent is 2.",
    ),
    SearchHit(
        chunk_id="html__doc#1",
        source="rent.pdf",
        section="Rent roll",
        as_of="2024-06-01",
        text="Twelve units.",
    ),
]

REPO = Path(__file__).resolve().parents[2]


def _search(query: str, k: int) -> list[SearchHit]:
    assert query == "rent"
    assert k == 2
    return list(_HITS)


def test_search_corpus_matches_the_tool_port():
    tools = LocalTools(_search, metrics=False)
    assert isinstance(tools, ToolPort)
    outcome = tools.call("search_corpus", {"query": "rent", "k": 2}, deadline=30)
    assert outcome.status == "ok"
    assert outcome.text == format_hits(_HITS)
    assert json.loads(outcome.text) == [hit.model_dump(exclude_none=True) for hit in _HITS]
    names = [spec.name for spec in tools.specs()]
    assert names == ["search_corpus", "calculate"]


def test_search_property_biases_query():
    seen: list[str] = []

    def search(query: str, k: int) -> list[SearchHit]:
        seen.append(query)
        assert k == 2
        return []

    tools = LocalTools(search, metrics=False)
    outcome = tools.call(
        "search_corpus",
        {"query": "asking price", "property": "20 Ohltown Rd", "k": 2},
        deadline=30,
    )
    assert outcome.status == "ok"
    assert seen == ["20 Ohltown Rd asking price"]


def test_calculate_is_arithmetic_and_rejects_an_unknown_name():
    tools = LocalTools(_search, metrics=False)
    ok = tools.call("calculate", {"expression": "min(95, 80) + 12.5"}, deadline=30)
    assert ok.status == "ok"
    assert ok.text == "92.5"
    blocked = tools.call("calculate", {"expression": "__import__('os')"}, deadline=30)
    assert blocked.status == "error"
    assert blocked.text.startswith("ERROR:")


def test_empty_search_is_a_json_array():
    tools = LocalTools(lambda query, k: [], metrics=False)
    outcome = tools.call("search_corpus", {"query": "missing"}, deadline=30)
    assert outcome.status == "ok"
    assert outcome.text == "[]"
    assert json.loads(outcome.text) == []


def test_noi_returns_75_and_zero_price_is_an_error():
    tools = LocalTools(lambda query, k: [], metrics=True)
    noi = tools.call(
        "property_metrics",
        {"operation": "noi", "income": 120, "operating_expenses": 45},
        deadline=30,
    )
    assert noi.status == "ok"
    assert noi.text == "75"
    bad = tools.call(
        "property_metrics",
        {"operation": "cap_rate", "noi": 75, "price": 0},
        deadline=30,
    )
    assert bad.status == "error"
    assert bad.text == "ERROR: zero_price: price is zero"


def test_search_corpus_is_unchanged_when_metrics_are_registered():
    tools = LocalTools(_search, metrics=True)
    outcome = tools.call("search_corpus", {"query": "rent", "k": 2}, deadline=30)
    assert outcome.status == "ok"
    assert json.loads(outcome.text) == [hit.model_dump(exclude_none=True) for hit in _HITS]
    assert [spec.name for spec in tools.specs()] == ["search_corpus", "calculate", "property_metrics"]


def test_irr_text_names_the_period_and_is_not_annualized():
    tools = LocalTools(lambda query, k: [], metrics=True)
    irr = tools.call(
        "property_metrics",
        {"operation": "irr", "cash_flows": [-100, 60, 60], "period": "monthly"},
        deadline=30,
    )
    assert irr.status == "ok"
    rate = float(irr.text.split()[0])
    assert rate == pytest.approx((-7 + 69**0.5) / 10, abs=1e-4)
    assert "monthly" in irr.text


class _Chunk:
    def __init__(self, text: str) -> None:
        self.chunk = {
            "chunk_id": "html__doc#0",
            "source": "om.pdf",
            "section": "Summary",
            "as_of": "2024-01-01",
            "text": text,
        }


class _StubIndex:
    def __init__(self) -> None:
        self.query = None
        self.k = None
        self.closed = False

    def search(self, query: str, k: int):
        self.query = query
        self.k = k
        return [_Chunk(query)]

    def close(self) -> None:
        self.closed = True


def test_port_pure_search_maps_index_hits_without_closing():
    index = _StubIndex()
    hits = search_corpus(index, "rent", k=2)
    assert index.closed is False
    assert index.query == "rent"
    assert index.k == 2
    assert hits == [
        SearchHit(
            chunk_id="html__doc#0",
            source="om.pdf",
            section="Summary",
            as_of="2024-01-01",
            text="rent",
        )
    ]


def test_tools_local_port_uses_stub_search_without_adapter_imports():
    """The tools-layer port must not reach adapters or src.rag."""
    path = REPO / "src" / "agent" / "tools" / "local_tools.py"
    source = path.read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        for name in names:
            assert not name.startswith("src.agent.adapters"), name
            assert not name.startswith("src.rag"), name

    tools = LocalTools(lambda query, k: list(_HITS), metrics=False)
    outcome = tools.call("search_corpus", {"query": "rent", "k": 2}, deadline=30)
    assert outcome.status == "ok"
    assert json.loads(outcome.text)[0]["chunk_id"] == "html__doc#0"


def test_without_a_search_the_local_tools_omit_search_corpus():
    tools = LocalTools(None)
    assert [spec.name for spec in tools.specs()] == ["calculate", "property_metrics"]
    assert "search_corpus" not in tools.args_models()
    assert tools.call("search_corpus", {"query": "rent"}, 0.0).status == "error"
    assert [spec.name for spec in LocalTools(lambda query, k: []).specs()][0] == "search_corpus"
