"""P5.15: write tools appear only with ENABLE_WRITE_TOOLS and advertise four hints."""

import asyncio

from mcp import Client

from src.corpus_mcp.ledger import JsonlLedger
from src.corpus_mcp.server import build_server


class _Backend:
    def search(self, query, k, *, doc_types, as_of_min):
        return []


def _tools(enable: bool, tmp_path=None):
    ledger = JsonlLedger(tmp_path / "tickets.jsonl") if tmp_path else None

    async def go():
        server = build_server(
            _Backend(),
            enable_write_tools=enable,
            ledger=ledger,
            caller="test-caller",
        )
        async with Client(server) as client:
            return (await client.list_tools()).tools

    return asyncio.run(go())


def test_write_tools_absent_without_the_env():
    names = [t.name for t in _tools(False)]
    assert names == ["search_corpus", "calculate", "property_metrics"]


def test_write_tools_present_with_four_hints(tmp_path):
    by_name = {t.name: t for t in _tools(True, tmp_path)}
    assert set(by_name) == {
        "search_corpus",
        "calculate",
        "property_metrics",
        "request_more_details",
        "submit_offer",
    }
    for name in ("request_more_details", "submit_offer"):
        ann = by_name[name].annotations
        assert ann.read_only_hint is False
        assert ann.destructive_hint is True
        assert ann.idempotent_hint is True
        assert ann.open_world_hint is False
