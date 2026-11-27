"""Interim local ToolPort. Public API: `LocalTools`.

`search_corpus` uses an index that is already open. This port opens that index
once when it is the owner, then reuses it for every call. A search error does
not close it. `close` runs when the owner is finished. `reopen` runs only when
an outside caller asks. Phase 5 replaces `search_corpus` with the MCP server;
this class is the removal point. `calculate` and `property_metrics` stay here.
A metrics error becomes `ERROR:` text.
"""

from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field

from src.agent.adapters.corpus_search import SearchHit, open_index, search_corpus
from src.agent.domain.ports import CorpusIndex
from src.agent.domain.types import ToolOutcome
from src.agent.tools.calculate import CALCULATE, calculate
from src.agent.tools.property_metrics import PROPERTY_METRICS, PropertyMetricsError, property_metrics
from src.agent.tools.registry import Args, ToolSpec


class SearchArgs(Args):
    query: str = Field(min_length=1)
    k: int = Field(default=5, ge=1, le=20)


class SearchText(BaseModel):
    """Success shape until a later task attaches the hit model."""

    model_config = ConfigDict(extra="forbid")

    text: str


SEARCH_CORPUS = ToolSpec(
    name="search_corpus",
    args_model=SearchArgs,
    result_model=SearchText,
    safe=True,
    side_effect=False,
)


class LocalTools:
    """Tools the loop can call before MCP exists.

    Pass `search` in tests. Otherwise pass an open `index`, or neither and this
    port opens one. Every search uses that same index.
    """

    def __init__(
        self,
        search: Callable[[str, int], list[SearchHit]] | None = None,
        *,
        index: CorpusIndex | None = None,
        opener: Callable[[], CorpusIndex] | None = None,
        calculate: bool = True,
        metrics: bool = True,
    ) -> None:
        if search is not None and index is not None:
            raise TypeError("pass a search stub or an open index, not both")
        self._opener = opener or open_index
        self._search = search
        self._closed = False
        self._calculate = calculate
        self._metrics = metrics
        if search is None and index is None:
            index = self._opener()
        self._index = index

    def close(self) -> None:
        """Release the index once. A search does not call this."""
        if self._index is None or self._closed:
            return
        self._index.close()
        self._closed = True

    def reopen(self) -> None:
        """Close the current index and open another. Only an outside caller asks."""
        if self._search is not None or self._index is None:
            raise RuntimeError("no index to reopen")
        self.close()
        self._index = self._opener()
        self._closed = False

    def _lookup(self, query: str, k: int) -> list[SearchHit]:
        """One search on the open index. A stub search stands in for tests."""
        if self._search is not None:
            return self._search(query, k)
        if self._index is None:
            raise RuntimeError("corpus index is not open")
        return search_corpus(self._index, query, k=k)

    def specs(self) -> list[ToolSpec]:
        """The tools the model may see. Order is stable."""
        tools = [SEARCH_CORPUS]
        if self._calculate:
            tools.append(CALCULATE)
        if self._metrics:
            tools.append(PROPERTY_METRICS)
        return tools

    def args_models(self) -> dict[str, type[BaseModel]]:
        return {spec.name: spec.args_model for spec in self.specs()}

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        """Run one known tool. `deadline` is the executor's request deadline."""
        del deadline
        if name == "search_corpus":
            return _search(self._lookup, args)
        if name == "calculate" and self._calculate:
            return _calculate(args)
        if name == "property_metrics" and self._metrics:
            return _metrics(args)
        return ToolOutcome(text=f"ERROR: unknown tool {name}", status="error")


def _search(search: Callable[[str, int], list[SearchHit]], args: dict) -> ToolOutcome:
    k = int(args.get("k", 5))
    hits = search(str(args["query"]), k)
    if not hits:
        return ToolOutcome(text="No hits.", status="ok")
    blocks = [
        f"{hit.chunk_id} | {hit.source} | {hit.section} | as_of {hit.as_of}\n{hit.text}"
        for hit in hits
    ]
    return ToolOutcome(text="\n\n".join(blocks), status="ok")


def _metrics(args: dict) -> ToolOutcome:
    result = property_metrics(args)
    if isinstance(result, PropertyMetricsError):
        return ToolOutcome(text=f"ERROR: {result.code}: {result.message}", status="error")
    text = _plain(result.value)
    if result.period:
        text = f"{text} per {result.period} period"
    return ToolOutcome(text=text, status="ok")


def _calculate(args: dict) -> ToolOutcome:
    try:
        value = calculate(str(args["expression"]))
    except ValueError as exc:
        return ToolOutcome(text=f"ERROR: {exc}", status="error")
    return ToolOutcome(text=_plain(value), status="ok")


def _plain(value: int | float) -> str:
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)
