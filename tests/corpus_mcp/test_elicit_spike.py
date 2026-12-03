"""P5.13 learn: elicitation round trip in-process (legacy Client mode).

`Client(MCPServer, mode="legacy")` supports `ctx.elicit` over InMemoryTransport.
`mode="auto"` raises `NoBackChannelError` on elicit.
Without an `elicitation_callback`, the server sees `MCPError: Elicitation not supported`.
"""

import asyncio

from mcp import Client, types
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.context import Context
from pydantic import BaseModel, Field


class _Confirm(BaseModel):
    confirm: bool = Field(description="Whether the user accepts")


def _server_that_records(box: dict, *, catch: bool = False) -> MCPServer:
    server = MCPServer("elicit-spike")

    @server.tool()
    async def ask(ctx: Context) -> str:
        try:
            result = await ctx.elicit("Confirm the write?", _Confirm)
        except BaseException as exc:
            box["outcome"] = ("error", type(exc).__name__, str(exc))
            if catch:
                return f"err:{type(exc).__name__}"
            raise
        box["outcome"] = (
            "result",
            type(result).__name__,
            result.action,
            getattr(result, "data", None),
        )
        return result.action

    return server


def _run(coro):
    return asyncio.run(coro)


async def _accept(_ctx, _params):
    return types.ElicitResult(action="accept", content={"confirm": True})


async def _decline(_ctx, _params):
    return types.ElicitResult(action="decline")


async def _cancel(_ctx, _params):
    return types.ElicitResult(action="cancel")


def test_accept_returns_accepted_elicitation_with_data():
    box: dict = {}

    async def go():
        async with Client(_server_that_records(box), elicitation_callback=_accept, mode="legacy") as client:
            result = await client.call_tool("ask", {})
            assert not result.is_error
            assert result.content[0].text == "accept"

    _run(go())
    kind, name, action, data = box["outcome"]
    assert kind == "result"
    assert name == "AcceptedElicitation"
    assert action == "accept"
    assert isinstance(data, _Confirm)
    assert data.confirm is True


def test_decline_returns_declined_elicitation():
    box: dict = {}

    async def go():
        async with Client(_server_that_records(box), elicitation_callback=_decline, mode="legacy") as client:
            result = await client.call_tool("ask", {})
            assert not result.is_error
            assert result.content[0].text == "decline"

    _run(go())
    kind, name, action, data = box["outcome"]
    assert (kind, name, action, data) == ("result", "DeclinedElicitation", "decline", None)


def test_cancel_returns_cancelled_elicitation():
    box: dict = {}

    async def go():
        async with Client(_server_that_records(box), elicitation_callback=_cancel, mode="legacy") as client:
            result = await client.call_tool("ask", {})
            assert not result.is_error
            assert result.content[0].text == "cancel"

    _run(go())
    kind, name, action, data = box["outcome"]
    assert (kind, name, action, data) == ("result", "CancelledElicitation", "cancel", None)


def test_client_without_callback_raises_mcp_error_elicitation_not_supported():
    """Unsupported clients: default callback returns ErrorData; tool sees MCPError."""
    box: dict = {}

    async def go():
        async with Client(_server_that_records(box, catch=True), mode="legacy") as client:
            result = await client.call_tool("ask", {})
            assert not result.is_error
            assert "MCPError" in result.content[0].text

    _run(go())
    kind, name, message = box["outcome"]
    assert kind == "error"
    assert name == "MCPError"
    assert "Elicitation not supported" in message


def test_auto_mode_has_no_back_channel_for_elicit():
    """Document the gap: Client(MCPServer) in auto mode cannot elicit."""
    box: dict = {}

    async def go():
        async with Client(
            _server_that_records(box, catch=True),
            elicitation_callback=_accept,
            mode="auto",
        ) as client:
            result = await client.call_tool("ask", {})
            assert "NoBackChannelError" in result.content[0].text

    _run(go())
    kind, name, _message = box["outcome"]
    assert kind == "error"
    assert name == "NoBackChannelError"
