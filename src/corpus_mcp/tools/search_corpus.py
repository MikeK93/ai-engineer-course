"""`search_corpus` MCP tool. Public API: `SearchBackend`, `DocType`, `register`."""

from typing import Annotated, Literal, Protocol

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from src.contracts.search_hit import SearchHit, format_hits
from src.contracts.search_query import with_property_focus
from src.corpus_mcp.policy import DENIED, Denied, resolve_doc_types

DocType = Literal["listing", "single_asset_om", "fund_om", "other", "internal"]


class SearchBackend(Protocol):
    """What the server searches. `doc_types` None means every kind."""

    def search(
        self, query: str, k: int, *, doc_types: tuple[str, ...] | None, as_of_min: str | None
    ) -> list[SearchHit]: ...


def register(
    server: MCPServer,
    *,
    descriptions: dict,
    backend: SearchBackend,
    allowed_doc_types: tuple[str, ...] | None = None,
    **_unused,
) -> None:
    """Attach `search_corpus` to `server`. Descriptions are loaded by the composition root."""
    text = descriptions["search_corpus"]
    params = text["params"]

    @server.tool(
        name="search_corpus",
        description=text["description"],
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def search_corpus_tool(
        query: Annotated[str, Field(min_length=2, max_length=200, description=params["query"])],
        property: Annotated[
            str | None,
            Field(min_length=1, description=params["property"]),
        ] = None,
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
        focused = with_property_focus(query, property)
        return format_hits(backend.search(focused, k, doc_types=doc_types, as_of_min=as_of_min))
