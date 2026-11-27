"""Interim local ToolPort. A stub search stands in for the corpus."""

import pytest

from src.agent.adapters.corpus_search import SearchHit
from src.agent.adapters.local_tools import LocalTools
from src.agent.domain.ports import ToolPort


def _search(query: str, k: int) -> list[SearchHit]:
    assert query == "rent"
    assert k == 2
    return [SearchHit("html__doc#0", "om.pdf", "Summary", "2024-01-01", "Rent is 2.")]


def test_search_corpus_matches_the_tool_port():
    tools = LocalTools(_search, metrics=False)
    assert isinstance(tools, ToolPort)
    outcome = tools.call("search_corpus", {"query": "rent", "k": 2}, deadline=30)
    assert outcome.status == "ok"
    assert "html__doc#0" in outcome.text
    assert "Rent is 2." in outcome.text
    names = [spec.name for spec in tools.specs()]
    assert names == ["search_corpus", "calculate"]


def test_calculate_is_arithmetic_and_rejects_an_unknown_name():
    tools = LocalTools(_search, metrics=False)
    ok = tools.call("calculate", {"expression": "min(95, 80) + 12.5"}, deadline=30)
    assert ok.status == "ok"
    assert ok.text == "92.5"
    blocked = tools.call("calculate", {"expression": "__import__('os')"}, deadline=30)
    assert blocked.status == "error"
    assert blocked.text.startswith("ERROR:")


def test_empty_search_says_there_were_no_hits():
    tools = LocalTools(lambda query, k: [], metrics=False)
    outcome = tools.call("search_corpus", {"query": "missing"}, deadline=30)
    assert outcome.status == "ok"
    assert outcome.text == "No hits."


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
    assert "html__doc#0" in outcome.text
    assert "Rent is 2." in outcome.text
    assert [spec.name for spec in tools.specs()] == ["search_corpus", "calculate", "property_metrics"]


class _Chunk:
    def __init__(self, text: str) -> None:
        self.chunk = {
            "chunk_id": "html__doc#0",
            "source": "om.pdf",
            "section": "Summary",
            "as_of": "2024-01-01",
            "text": text,
        }


class _PortIndex:
    def __init__(self, *, fail_first: bool) -> None:
        self.fail_first = fail_first
        self.queries: list[str] = []
        self.closed = False

    def search(self, query: str, k: int):
        self.queries.append(query)
        if self.fail_first and len(self.queries) == 1:
            raise RuntimeError("down")
        return [_Chunk(query)]

    def close(self) -> None:
        self.closed = True


def test_the_port_opens_once_and_a_search_error_does_not_close():
    opened: list[_PortIndex] = []

    def opener() -> _PortIndex:
        index = _PortIndex(fail_first=not opened)
        opened.append(index)
        return index

    tools = LocalTools(opener=opener, metrics=False)
    with pytest.raises(RuntimeError, match="down"):
        tools.call("search_corpus", {"query": "rent", "k": 2}, deadline=30)
    ok = tools.call("search_corpus", {"query": "tax", "k": 2}, deadline=30)
    assert len(opened) == 1
    assert opened[0].closed is False
    assert opened[0].queries == ["rent", "tax"]
    assert ok.status == "ok"
    assert "tax" in ok.text
    tools.close()
    assert opened[0].closed is True
    tools.reopen()
    assert len(opened) == 2
    assert opened[0].closed is True
    assert opened[1].closed is False
    again = tools.call("search_corpus", {"query": "rent", "k": 2}, deadline=30)
    assert again.status == "ok"
    assert opened[1].queries == ["rent"]
    assert len(opened) == 2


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
