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
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Literal, Protocol

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from src.contracts.search_hit import SearchHit, format_hits
from src.corpus_mcp.index_backend import IndexBackend

log = logging.getLogger("corpus_mcp")
ROOT = Path(__file__).resolve().parents[2]
DESCRIPTIONS = ROOT / "prompts" / "mcp" / "mcp-v1.json"
DENIED = "not available for this account"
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
        if doc_type is None:
            doc_types = allowed_doc_types
        elif allowed_doc_types is not None and doc_type not in allowed_doc_types:
            raise ToolError(DENIED)
        else:
            doc_types = (doc_type,)
        return format_hits(backend.search(query, k, doc_types=doc_types, as_of_min=as_of_min))

    return server


class _FakeBackend:
    """One fixed hit. Lets the stdio test run without an index."""

    def search(self, query, k, *, doc_types, as_of_min):
        return [SearchHit(chunk_id="fake#0", source="fake.pdf", section="S", as_of="2024-01-01", text=query)]


def allowed_from_env(env: Mapping[str, str]) -> tuple[str, ...] | None:
    """`ALLOWED_DOC_TYPES=a,b` as a tuple. Unset or empty means every kind."""
    names = tuple(n.strip() for n in env.get("ALLOWED_DOC_TYPES", "").split(",") if n.strip())
    return names or None


def backend_from_env(env: Mapping[str, str]) -> SearchBackend:
    """`CORPUS_BACKEND=fake` for tests; otherwise the index at `HW03_INDEX` (default `index/`)."""
    if env.get("CORPUS_BACKEND") == "fake":
        return _FakeBackend()
    index_dir = env.get("HW03_INDEX")
    return IndexBackend(Path(index_dir) if index_dir else None)


def main() -> None:
    """Run the server on stdio with the backend and allow-list from env."""
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    allowed = allowed_from_env(os.environ)
    fake = os.environ.get("CORPUS_BACKEND") == "fake"
    log.info(
        "corpus-mcp: starting, backend=%s, index=%s, allowed_doc_types=%s",
        "fake" if fake else "index",
        os.environ.get("HW03_INDEX") or "default",
        ",".join(allowed) if allowed else "all",
    )
    server = build_server(backend_from_env(os.environ), allowed)
    log.info("corpus-mcp: ready, waiting for JSON-RPC on stdin (Ctrl+C to stop)")
    server.run()


if __name__ == "__main__":
    main()
