"""Corpus MCP server. Public API: `build_server`, `SearchBackend`, `DENIED`, `main`.

`build_server` exposes one read-only tool, `search_corpus`, over a `SearchBackend`.
The server never sees the retriever. `main` picks the backend from env and runs stdio.
Stdout is the protocol: never `print()` here. Logs go to stderr.
The model-facing text lives in `prompts/mcp/mcp-v1.json`.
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
    text = json.loads(DESCRIPTIONS.read_text(encoding="utf-8"))["search_corpus"]
    params = text["params"]
    server = MCPServer("hw03-corpus")

    @server.tool(
        name="search_corpus",
        description=text["description"],
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def search_corpus_tool(
        query: Annotated[str, Field(min_length=2, max_length=200, description=params["query"])],
        doc_type: Annotated[DocType | None, Field(description=params["doc_type"])] = None,
        as_of_min: Annotated[
            str | None,
            Field(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$", description=params["as_of_min"]),
        ] = None,
        k: Annotated[int, Field(ge=1, le=8, description=params["k"])] = 5,
    ) -> str:
        try:
            doc_types = resolve_doc_types(doc_type, allowed_doc_types)
        except Denied:
            raise ToolError(DENIED) from None
        return format_hits(backend.search(query, k, doc_types=doc_types, as_of_min=as_of_min))

    return server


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