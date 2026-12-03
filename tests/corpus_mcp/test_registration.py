"""P5.13a: tools register via an explicit list in the composition root."""

import asyncio
from pathlib import Path

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

from src.contracts.search_hit import SearchHit
from src.corpus_mcp.server import TOOLS, build_server
from src.corpus_mcp.tools import search_corpus as search_mod


class _Backend:
    def search(self, query, k, *, doc_types, as_of_min):
        return [SearchHit(chunk_id="a#0", source="om.pdf", section="S", as_of="2024-01-01", text="Rent is 2.")]


def _list(server: MCPServer) -> list[str]:
    async def go():
        async with Client(server) as client:
            return [t.name for t in (await client.list_tools()).tools]

    return asyncio.run(go())


def register_dummy(server: MCPServer, *, descriptions: dict, **_unused) -> None:
    """One-line addition to TOOLS should surface this name."""

    @server.tool(
        name="dummy_ping",
        description="Spike-only dummy.",
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def dummy_ping() -> str:
        return "pong"


def test_default_tools_list_matches_the_previous_three():
    assert _list(build_server(_Backend())) == ["search_corpus", "calculate", "property_metrics"]


def test_a_dummy_tool_registers_with_one_line_in_the_root():
    names = _list(build_server(_Backend(), tools=(*TOOLS, register_dummy)))
    assert names == ["search_corpus", "calculate", "property_metrics", "dummy_ping"]


def test_search_backend_protocol_lives_beside_the_tool():
    assert search_mod.SearchBackend is not None
    assert Path(search_mod.__file__).name == "search_corpus.py"
