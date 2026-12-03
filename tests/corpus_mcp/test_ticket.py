"""P5.14: server-side ticket tool + ledger. Logic from tools_core; no src.agent."""

import asyncio
from pathlib import Path

from mcp import Client, types
from mcp.server.mcpserver import MCPServer

from src.corpus_mcp.ledger import JsonlLedger
from src.corpus_mcp.tools import request_more_details as ticket_mod


def _descriptions() -> dict:
    return {
        "request_more_details": {
            "description": "Ask for a missing fact.",
            "params": {"title": "title", "body": "body"},
        }
    }


async def _accept_yes(_ctx, _params):
    return types.ElicitResult(action="accept", content={"confirm": True})


def test_same_call_twice_stores_one_record(tmp_path: Path):
    ledger = JsonlLedger(tmp_path / "tickets.jsonl")
    server = MCPServer("ticket-test")
    ticket_mod.register(
        server,
        descriptions=_descriptions(),
        ledger=ledger,
        caller="caller-1",
    )

    async def go():
        async with Client(server, elicitation_callback=_accept_yes, mode="legacy") as client:
            first = await client.call_tool(
                "request_more_details",
                {"title": "Rent roll", "body": "Need it."},
            )
            second = await client.call_tool(
                "request_more_details",
                {"title": "Rent roll", "body": "Need it."},
            )
            return first.content[0].text, second.content[0].text

    first, second = asyncio.run(go())
    assert first == "created"
    assert second == "already_created"
    lines = ledger.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert "key" in lines[0]
    assert '"title": "Rent roll"' in lines[0]


def test_key_is_not_an_argument():
    server = MCPServer("ticket-schema")
    ticket_mod.register(
        server,
        descriptions=_descriptions(),
        ledger=JsonlLedger(Path("unused.jsonl")),
        caller="c",
    )

    async def go():
        async with Client(server) as client:
            tool = (await client.list_tools()).tools[0]
            return tool.input_schema

    schema = asyncio.run(go())
    assert set(schema["properties"]) == {"title", "body"}
    assert "key" not in schema["properties"]


def test_module_does_not_import_src_agent():
    source = Path(ticket_mod.__file__).read_text(encoding="utf-8")
    assert "src.agent" not in source
    assert "import litellm" not in source
