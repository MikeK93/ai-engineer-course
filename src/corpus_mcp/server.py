"""Corpus MCP server. Public API: `build_server`, `SearchBackend`, `DENIED`, `main`.

`build_server` exposes read-only tools over a `SearchBackend` plus pure calculators.
The server never sees the retriever. `main` picks the backend from env and runs stdio.
Stdout is the protocol: never `print()` here. Logs go to stderr.
The model-facing text lives in `prompts/mcp/mcp-v1.json`.
Pure arithmetic and metrics logic lives in `src.tools_core` (not `src.agent`).
"""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Annotated, Literal, Protocol

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from src.contracts.search_hit import SearchHit, format_hits
from src.corpus_mcp.config import Config
from src.corpus_mcp.index_backend import IndexBackend, IndexUnavailable
from src.corpus_mcp.policy import DENIED, Denied, resolve_doc_types
from src.tools_core.calculate import calculate
from src.tools_core.property_metrics import PropertyMetricsError, property_metrics

log = logging.getLogger("corpus_mcp")
ROOT = Path(__file__).resolve().parents[2]
DESCRIPTIONS = ROOT / "prompts" / "mcp" / "mcp-v1.json"
DocType = Literal["listing", "single_asset_om", "fund_om", "other"]


class SearchBackend(Protocol):
    """What the server searches. `doc_types` None means every kind."""

    def search(
        self, query: str, k: int, *, doc_types: tuple[str, ...] | None, as_of_min: str | None
    ) -> list[SearchHit]: ...


def build_server(backend: SearchBackend, allowed_doc_types: tuple[str, ...] | None = None) -> MCPServer:
    """One server over `backend`. `allowed_doc_types` None allows every kind."""
    text = json.loads(DESCRIPTIONS.read_text(encoding="utf-8"))
    search_text = text["search_corpus"]
    calc_text = text["calculate"]
    metrics_text = text["property_metrics"]
    search_params = search_text["params"]
    calc_params = calc_text["params"]
    metrics_params = metrics_text["params"]
    server = MCPServer("hw03-corpus")

    @server.tool(
        name="search_corpus",
        description=search_text["description"],
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def search_corpus_tool(
        query: Annotated[str, Field(min_length=2, max_length=200, description=search_params["query"])],
        doc_type: Annotated[DocType | None, Field(description=search_params["doc_type"])] = None,
        as_of_min: Annotated[
            str | None,
            Field(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$", description=search_params["as_of_min"]),
        ] = None,
        k: Annotated[int, Field(ge=1, le=8, description=search_params["k"])] = 5,
    ) -> str:
        try:
            doc_types = resolve_doc_types(doc_type, allowed_doc_types)
        except Denied:
            raise ToolError(DENIED) from None
        return format_hits(backend.search(query, k, doc_types=doc_types, as_of_min=as_of_min))

    @server.tool(
        name="calculate",
        description=calc_text["description"],
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def calculate_tool(
        expression: Annotated[
            str, Field(min_length=1, max_length=200, description=calc_params["expression"])
        ],
    ) -> str:
        # Return ERROR: text (not ToolError) so the agent sees the same string as LocalTools.
        try:
            return _plain(calculate(expression))
        except ValueError as exc:
            return f"ERROR: {exc}"

    @server.tool(
        name="property_metrics",
        description=metrics_text["description"],
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def property_metrics_tool(
        operation: Annotated[
            Literal["noi", "cap_rate", "cash_on_cash", "equity_multiple", "irr"],
            Field(description=metrics_params["operation"]),
        ],
        income: Annotated[float | None, Field(description=metrics_params["income"])] = None,
        operating_expenses: Annotated[
            float | None, Field(description=metrics_params["operating_expenses"])
        ] = None,
        noi: Annotated[float | None, Field(description=metrics_params["noi"])] = None,
        price: Annotated[float | None, Field(description=metrics_params["price"])] = None,
        annual_pre_tax_cash_flow: Annotated[
            float | None, Field(description=metrics_params["annual_pre_tax_cash_flow"])
        ] = None,
        equity_invested: Annotated[
            float | None, Field(description=metrics_params["equity_invested"])
        ] = None,
        total_distributions: Annotated[
            float | None, Field(description=metrics_params["total_distributions"])
        ] = None,
        cash_flows: Annotated[
            list[float] | None, Field(description=metrics_params["cash_flows"])
        ] = None,
        period: Annotated[
            Literal["annual", "monthly"] | None, Field(description=metrics_params["period"])
        ] = None,
    ) -> str:
        payload = {
            "operation": operation,
            "income": income,
            "operating_expenses": operating_expenses,
            "noi": noi,
            "price": price,
            "annual_pre_tax_cash_flow": annual_pre_tax_cash_flow,
            "equity_invested": equity_invested,
            "total_distributions": total_distributions,
            "cash_flows": cash_flows,
            "period": period,
        }
        # Drop Nones so unknown-field / missing-field rules match the local port.
        compact = {key: value for key, value in payload.items() if value is not None}
        result = property_metrics(compact)
        # Same ERROR: shape as LocalTools; avoid ToolError's "Error executing tool …" wrap.
        if isinstance(result, PropertyMetricsError):
            return f"ERROR: {result.code}: {result.message}"
        text_out = _plain(result.value)
        if result.period:
            text_out = f"{text_out} per {result.period} period"
        return text_out

    return server


def _plain(value: int | float) -> str:
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)


def serve(config: Config, backend: SearchBackend) -> None:
    """Log, build and run the server on `backend`. Shared by `main` and the test entry.

    Stdio is the default. `transport=http` runs streamable-HTTP (one process, index once).
    Stdout stays clean: never `print()`; logs go to stderr.
    """
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    allowed = config.allowed_doc_types
    log.info(
        "corpus-mcp: starting, backend=%s, index=%s, transport=%s, allowed_doc_types=%s",
        config.backend,
        config.index_dir or "default",
        config.transport,
        ",".join(allowed) if allowed else "all",
    )
    server = build_server(backend, allowed)
    if config.transport == "http":
        url = config.listen_url()
        log.info("corpus-mcp: ready, streamable-http at %s (Ctrl+C to stop)", url)
        server.run(transport="streamable-http", host=config.host, port=config.port)
        return
    log.info("corpus-mcp: ready, waiting for JSON-RPC on stdin (Ctrl+C to stop)")
    server.run()


def main() -> None:
    """Run the server with the index, transport, and allow-list from env, read once."""
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    config = Config.from_env(os.environ)
    try:
        backend = IndexBackend(config.index_dir)
    except IndexUnavailable as exc:
        log.error("corpus-mcp: %s", exc)
        raise SystemExit(1) from None
    serve(config, backend)


if __name__ == "__main__":
    main()
