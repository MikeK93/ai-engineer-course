"""P5.20: append-only audit ledger; no raw args in the file."""

import asyncio
import json
from pathlib import Path

from mcp import Client, types

from src.corpus_mcp.audit import AuditLedger
from src.corpus_mcp.ledger import JsonlLedger
from src.corpus_mcp.server import build_server


class _Backend:
    def search(self, query, k, *, doc_types, as_of_min):
        return []


async def _accept(_ctx, _params):
    return types.ElicitResult(action="accept", content={"confirm": True})


async def _decline(_ctx, _params):
    return types.ElicitResult(action="decline")


def test_confirmed_and_declined_each_leave_one_audit_line(tmp_path: Path):
    tickets = JsonlLedger(tmp_path / "tickets.jsonl")
    audit = AuditLedger(tmp_path / "audit.jsonl")
    server = build_server(
        _Backend(),
        enable_write_tools=True,
        ledger=tickets,
        audit=audit,
        caller="c1",
        role="writer",
    )
    args = {"title": "Rent roll", "body": "Need it."}

    async def go():
        async with Client(server, elicitation_callback=_accept, mode="legacy") as client:
            await client.call_tool("request_more_details", args)
        async with Client(server, elicitation_callback=_decline, mode="legacy") as client:
            await client.call_tool("request_more_details", args)

    asyncio.run(go())
    lines = audit.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    rows = [json.loads(line) for line in lines]
    assert {r["decision"] for r in rows} == {"confirmed", "declined"}
    for row in rows:
        assert "args_sha256" in row
        assert "Need it." not in json.dumps(row)
        assert "Rent roll" not in json.dumps(row)
