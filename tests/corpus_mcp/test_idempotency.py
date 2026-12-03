"""P5.18: server idempotency via ledger keys survives a new server instance."""

import asyncio
from pathlib import Path

from mcp import Client, types

from src.corpus_mcp.ledger import JsonlLedger
from src.corpus_mcp.server import build_server


class _Backend:
    def search(self, query, k, *, doc_types, as_of_min):
        return []


async def _accept_yes(_ctx, _params):
    return types.ElicitResult(action="accept", content={"confirm": True})


def test_same_call_twice_and_across_restart_is_one_record(tmp_path: Path):
    path = tmp_path / "tickets.jsonl"
    args = {"title": "Rent roll", "body": "Need it."}

    async def once(ledger: JsonlLedger) -> str:
        server = build_server(
            _Backend(),
            enable_write_tools=True,
            ledger=ledger,
            caller="caller-1",
        )
        async with Client(server, elicitation_callback=_accept_yes, mode="legacy") as client:
            result = await client.call_tool("request_more_details", args)
            return result.content[0].text

    first = asyncio.run(once(JsonlLedger(path)))
    second = asyncio.run(once(JsonlLedger(path)))
    assert first == "created"
    assert second == "already_created"
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1
