"""Local ToolPort. Public API: `LocalTools`.

Accepts a bound search callable and optional calculate/metrics flags. It does not
open, close, or own a corpus index. App wiring supplies the search callable.
Phase 5 replaces `search_corpus` with the MCP server; this class is the removal point.
"""

from collections.abc import Callable

from pydantic import BaseModel

from src.agent.domain.types import ToolOutcome
from src.agent.tools.calculate import CALCULATE, run_calculate
from src.agent.tools.property_metrics import PROPERTY_METRICS, run_metrics
from src.agent.tools.registry import ToolSpec
from src.agent.tools.search_corpus import SEARCH_CORPUS, SearchHit, run_search


class LocalTools:
    """Tools the loop can call before MCP exists. Pass a search stub or a bound index search."""

    def __init__(
        self,
        search: Callable[[str, int], list[SearchHit]] | None,
        *,
        calculate: bool = True,
        metrics: bool = True,
    ) -> None:
        self._search = search
        self._calculate = calculate
        self._metrics = metrics

    def specs(self) -> list[ToolSpec]:
        """The tools the model may see. Order is stable."""
        tools = [SEARCH_CORPUS] if self._search is not None else []
        if self._calculate:
            tools.append(CALCULATE)
        if self._metrics:
            tools.append(PROPERTY_METRICS)
        return tools

    def args_models(self) -> dict[str, type[BaseModel]]:
        return {spec.name: spec.args_model for spec in self.specs()}

    def tool_results(self) -> dict[str, type[BaseModel]]:
        """The production executor does not call this; `diagnostics_tool_results` does.

        Plain-text tools are not included.
        """
        return {"search_corpus": SEARCH_CORPUS.tool_result}

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        """Run one known tool. `deadline` is the executor's request deadline."""
        del deadline
        if name == "search_corpus" and self._search is not None:
            return run_search(self._search, args)
        if name == "calculate" and self._calculate:
            return run_calculate(args)
        if name == "property_metrics" and self._metrics:
            return run_metrics(args)
        return ToolOutcome(text=f"ERROR: unknown tool {name}", status="error")
