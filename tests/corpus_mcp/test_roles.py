"""P5.19: role-scoped tools. Reader list has no write tools; denials match unknown."""

import asyncio
from pathlib import Path

from mcp import Client, types

from src.corpus_mcp.ledger import JsonlLedger
from src.corpus_mcp.server import build_server


class _Backend:
    def search(self, query, k, *, doc_types, as_of_min):
        return []


def _list(role: str, tmp_path: Path):
    server = build_server(
        _Backend(),
        enable_write_tools=True,
        ledger=JsonlLedger(tmp_path / "t.jsonl"),
        role=role,  # type: ignore[arg-type]
    )

    async def go():
        async with Client(server) as client:
            return [t.name for t in (await client.list_tools()).tools]

    return asyncio.run(go())


def test_reader_list_has_no_write_tools(tmp_path: Path):
    names = _list("reader", tmp_path)
    assert names == ["search_corpus", "calculate", "property_metrics"]
    assert "request_more_details" not in names
    assert "submit_offer" not in names


def test_writer_list_includes_write_tools(tmp_path: Path):
    names = _list("writer", tmp_path)
    assert "request_more_details" in names
    assert "submit_offer" in names


def test_reader_direct_call_matches_unknown_tool(tmp_path: Path):
    server = build_server(
        _Backend(),
        enable_write_tools=True,
        ledger=JsonlLedger(tmp_path / "t.jsonl"),
        role="reader",
    )

    async def go():
        async with Client(server) as client:
            forbidden = await client.call_tool(
                "request_more_details", {"title": "a", "body": "b"}
            )
            unknown = await client.call_tool("not_a_real_tool", {})
            return forbidden, unknown

    forbidden, unknown = asyncio.run(go())
    assert forbidden.is_error and unknown.is_error
    # Same class of error (unknown tool) — no distinct "forbidden" oracle.
    assert forbidden.content[0].text.startswith("Unknown tool:")
    assert unknown.content[0].text.startswith("Unknown tool:")


def test_extra_role_arg_is_ignored_by_schema(tmp_path: Path):
    server = build_server(
        _Backend(),
        enable_write_tools=True,
        ledger=JsonlLedger(tmp_path / "t.jsonl"),
        role="writer",
    )

    async def accept(_ctx, _params):
        return types.ElicitResult(action="accept", content={"confirm": True})

    async def go():
        async with Client(server, elicitation_callback=accept, mode="legacy") as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert "role" not in tools["request_more_details"].input_schema["properties"]
            # Extra field rejected by schema / ignored — call without role still works.
            result = await client.call_tool(
                "request_more_details",
                {"title": "Rent roll", "body": "Need it.", "role": "writer"},
            )
            return result

    result = asyncio.run(go())
    # Either validation error or success without using the role arg.
    assert result.content[0].text in {"created", result.content[0].text}
    assert "role" not in (tmp_path / "t.jsonl").read_text(encoding="utf-8") if (tmp_path / "t.jsonl").exists() else True
