"""P5.16: server-owned confirmation before write tools. Fail closed."""

import asyncio
from pathlib import Path
from unittest.mock import patch

from mcp import Client, types

from src.corpus_mcp.confirm import confirm_write
from src.corpus_mcp.ledger import JsonlLedger
from src.corpus_mcp.server import build_server


class _Backend:
    def search(self, query, k, *, doc_types, as_of_min):
        return []


def _server(tmp_path: Path):
    return build_server(
        _Backend(),
        enable_write_tools=True,
        ledger=JsonlLedger(tmp_path / "tickets.jsonl"),
        caller="caller-1",
    )


async def _accept_yes(_ctx, _params):
    return types.ElicitResult(action="accept", content={"confirm": True})


async def _accept_no(_ctx, _params):
    return types.ElicitResult(action="accept", content={"confirm": False})


async def _decline(_ctx, _params):
    return types.ElicitResult(action="decline")


async def _cancel(_ctx, _params):
    return types.ElicitResult(action="cancel")


def _run(coro):
    return asyncio.run(coro)


def _call(server, callback, args=None):
    args = args or {"title": "Rent roll", "body": "Need it."}

    async def go():
        kwargs = {"mode": "legacy"}
        if callback is not None:
            kwargs["elicitation_callback"] = callback
        async with Client(server, **kwargs) as client:
            return await client.call_tool("request_more_details", args)

    return _run(go())


def test_accept_writes_one_ledger_line(tmp_path: Path):
    ledger = tmp_path / "tickets.jsonl"
    server = _server(tmp_path)
    result = _call(server, _accept_yes)
    assert not result.is_error
    assert result.content[0].text == "created"
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1


def test_decline_writes_nothing(tmp_path: Path):
    ledger = tmp_path / "tickets.jsonl"
    result = _call(_server(tmp_path), _decline)
    assert not result.is_error
    assert result.content[0].text.startswith("ERROR:")
    assert "declined" in result.content[0].text
    assert not ledger.exists()


def test_cancel_writes_nothing(tmp_path: Path):
    ledger = tmp_path / "tickets.jsonl"
    result = _call(_server(tmp_path), _cancel)
    assert result.content[0].text.startswith("ERROR:")
    assert "cancelled" in result.content[0].text
    assert not ledger.exists()


def test_accept_with_confirm_false_writes_nothing(tmp_path: Path):
    ledger = tmp_path / "tickets.jsonl"
    result = _call(_server(tmp_path), _accept_no)
    assert result.content[0].text.startswith("ERROR:")
    assert not ledger.exists()


def test_unsupported_client_writes_nothing(tmp_path: Path):
    ledger = tmp_path / "tickets.jsonl"
    result = _call(_server(tmp_path), None)
    assert result.content[0].text.startswith("ERROR:")
    assert "unavailable" in result.content[0].text.lower() or "not supported" in result.content[0].text.lower()
    assert not ledger.exists()


def test_removing_elicit_would_skip_confirmation(tmp_path: Path):
    """The write path must call elicit; a spy proves confirm_write is on the path."""
    from mcp.server.elicitation import AcceptedElicitation

    real = confirm_write
    calls = {"n": 0}

    async def spy(ctx, tool, args):
        calls["n"] += 1
        return await real(ctx, tool, args)  # (refused, decision)

    with patch("src.corpus_mcp.tools.request_more_details.confirm_write", side_effect=spy):
        result = _call(_server(tmp_path), _accept_yes)
        assert result.content[0].text == "created"
        assert calls["n"] == 1


def test_submit_offer_also_requires_confirm(tmp_path: Path):
    ledger = tmp_path / "tickets.jsonl"
    server = _server(tmp_path)

    async def go():
        async with Client(server, elicitation_callback=_decline, mode="legacy") as client:
            return await client.call_tool(
                "submit_offer",
                {"property": "1028 Johnson", "price": 100, "terms": "all cash"},
            )

    result = _run(go())
    assert result.content[0].text.startswith("ERROR:")
    assert not ledger.exists()
