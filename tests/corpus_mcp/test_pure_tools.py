"""P5.12: calculate and property_metrics on the MCP server via tools_core."""

import asyncio
import json
from pathlib import Path

from mcp import Client

from src.agent.tools.calculate import calculate as local_calculate
from src.agent.tools.local_tools import LocalTools
from src.agent.tools.property_metrics import property_metrics as local_metrics
from src.contracts.search_hit import SearchHit
from src.corpus_mcp.server import build_server
from src.tools_core.calculate import calculate as core_calculate
from src.tools_core.property_metrics import property_metrics as core_metrics

ROOT = Path(__file__).resolve().parents[2]


class _Backend:
    def search(self, query, k, *, doc_types, as_of_min):
        return [SearchHit(chunk_id="a#0", source="om.pdf", section="S", as_of="2024-01-01", text="x")]


def _run(coro):
    return asyncio.run(coro)


def _list_tools(server):
    async def go():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    return _run(go())


async def _call(server, name, args):
    async with Client(server) as client:
        return await client.call_tool(name, args)


def test_tools_list_shows_search_calculate_and_property_metrics():
    tools = _list_tools(build_server(_Backend()))
    names = [t.name for t in tools]
    assert names == ["search_corpus", "calculate", "property_metrics"]
    by_name = {t.name: t for t in tools}
    for name in ("calculate", "property_metrics"):
        assert by_name[name].annotations.read_only_hint is True
        assert by_name[name].description


def test_tools_core_matches_agent_local_logic():
    assert core_calculate("min(95, 80) + 12.5") == local_calculate("min(95, 80) + 12.5")
    payload = {"operation": "noi", "income": 120, "operating_expenses": 45}
    assert core_metrics(payload).model_dump() == local_metrics(payload).model_dump()


def test_mcp_calculate_and_metrics_match_local_plain_text():
    server = build_server(_Backend())
    local = LocalTools(None)

    calc = _run(_call(server, "calculate", {"expression": "120 - 45"}))
    assert not calc.is_error
    assert calc.content[0].text == local.call("calculate", {"expression": "120 - 45"}, 0).text

    bad = _run(_call(server, "calculate", {"expression": "__import__('os')"}))
    assert not bad.is_error  # business errors are ERROR: text, not ToolError
    local_bad = local.call("calculate", {"expression": "__import__('os')"}, 0)
    assert local_bad.status == "error"
    assert bad.content[0].text == local_bad.text

    metrics = _run(
        _call(server, "property_metrics", {"operation": "noi", "income": 120, "operating_expenses": 45})
    )
    assert not metrics.is_error
    assert metrics.content[0].text == local.call(
        "property_metrics", {"operation": "noi", "income": 120, "operating_expenses": 45}, 0
    ).text

    zero = _run(_call(server, "property_metrics", {"operation": "cap_rate", "noi": 1, "price": 0}))
    assert not zero.is_error
    local_zero = local.call("property_metrics", {"operation": "cap_rate", "noi": 1, "price": 0}, 0)
    assert local_zero.status == "error"
    assert zero.content[0].text == local_zero.text


def test_mcp_descriptions_come_from_prompts_mcp():
    text = json.loads((ROOT / "prompts" / "mcp" / "mcp-v1.json").read_text(encoding="utf-8"))
    by_name = {t.name: t for t in _list_tools(build_server(_Backend()))}
    assert by_name["calculate"].description == text["calculate"]["description"]
    assert by_name["property_metrics"].description == text["property_metrics"]["description"]
