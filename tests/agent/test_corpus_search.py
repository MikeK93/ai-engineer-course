"""Corpus search adapter with a stub index. No live index and no paid call."""

import pytest

from src.agent.adapters.corpus_search import CorpusIndex
from src.agent.domain.ports import CorpusIndex as CorpusPort
from src.agent.domain.trace import ToolCallRecord
from src.agent.tools.search_corpus import SearchHit, search_corpus
from src.rag.index import Filters


class _Index:
    """A CorpusIndex. `search` records the call. `close` is separate."""

    def __init__(self, hits: list | None = None, error: Exception | None = None) -> None:
        self.hits = hits or []
        self.error = error
        self.closed = False
        self.query = None
        self.k = None

    def search(self, query: str, k: int):
        self.query = query
        self.k = k
        if self.error is not None:
            raise self.error
        return self.hits

    def close(self) -> None:
        self.closed = True


class _Hit:
    def __init__(self, chunk: dict) -> None:
        self.chunk = chunk


def _hit() -> SearchHit:
    return SearchHit(
        chunk_id="html__doc#0",
        source="om.pdf",
        section="Summary",
        as_of="2024-01-01",
        text="Rent is 2.",
    )


def test_stub_index_returns_search_hits_and_stays_open():
    index = _Index(
        [
            _Hit(
                {
                    "chunk_id": "html__doc#0",
                    "source": "om.pdf",
                    "section": "Summary",
                    "as_of": "2024-01-01",
                    "text": "Rent is 2.",
                }
            )
        ]
    )
    assert isinstance(index, CorpusPort)
    hits = search_corpus(index, "rent", k=3)
    assert index.closed is False
    assert index.query == "rent"
    assert index.k == 3
    assert hits == [_hit()]


def test_search_does_not_close_the_index_when_search_raises():
    index = _Index(error=RuntimeError("down"))
    with pytest.raises(RuntimeError, match="down"):
        search_corpus(index, "rent")
    assert index.closed is False


class _RawRetriever:
    """The HW02 shape: config and filters, plus close."""

    def __init__(self) -> None:
        self.hits: list = []
        self.error: Exception | None = None
        self.closes = 0
        self.query = None
        self.config = None
        self.filters = None
        self.k = None

    def search(self, query: str, config: str = "hybrid", *, filters=None, k: int = 5):
        self.query = query
        self.config = config
        self.filters = filters
        self.k = k
        if self.error is not None:
            raise self.error
        return self.hits

    def close(self) -> None:
        self.closes += 1


def test_hw02_retriever_is_adapted_and_close_is_explicit():
    raw = _RawRetriever()
    raw.hits = [
        _Hit(
            {
                "chunk_id": "html__doc#0",
                "source": "om.pdf",
                "section": "Summary",
                "as_of": "2024-01-01",
                "text": "Rent is 2.",
            }
        )
    ]
    index = CorpusIndex(raw)
    assert isinstance(index, CorpusPort)
    hits = search_corpus(index, "rent", k=3)
    assert raw.closes == 0
    assert raw.query == "rent"
    assert raw.config == "rerank"
    assert raw.filters == Filters()
    assert raw.k == 3
    assert hits == [_hit()]
    index.close()
    index.close()
    assert raw.closes == 1


def test_fake_retriever_populates_search_and_rerank_ms():
    class _Reranker:
        def __init__(self) -> None:
            self.calls = 0

        def rerank(self, query, hits, top=5):
            self.calls += 1
            return hits

    raw = _RawRetriever()
    raw.reranker = _Reranker()

    def search(query, config="hybrid", *, filters=None, k=5):
        raw.query = query
        raw.config = config
        raw.filters = filters
        raw.k = k
        if config == "rerank":
            return raw.reranker.rerank(query, raw.hits, top=k)
        return raw.hits

    raw.search = search
    index = CorpusIndex(raw)
    search_corpus(index, "rent", k=3)
    record = ToolCallRecord(
        step=1,
        name="search_corpus",
        args={"query": "rent"},
        status="ok",
        ms=index.search_ms + index.rerank_ms,
        result="[]",
        search_ms=index.search_ms,
        rerank_ms=index.rerank_ms,
    )
    assert raw.config == "rerank"
    assert raw.reranker.calls == 1
    assert record.search_ms >= 0
    assert record.rerank_ms >= 0


def test_adapted_search_error_does_not_close_the_hw02_retriever():
    raw = _RawRetriever()
    raw.error = RuntimeError("down")
    index = CorpusIndex(raw)
    with pytest.raises(RuntimeError, match="down"):
        search_corpus(index, "rent")
    assert raw.closes == 0
