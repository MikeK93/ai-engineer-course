"""MCP server for `search_corpus`. In-process client plus one real stdio subprocess."""

import asyncio
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from mcp import Client

from src.corpus_mcp.server import DENIED, build_server
from src.contracts.search_hit import SearchHit

ROOT = Path(__file__).resolve().parents[2]


class _Backend:
    """A SearchBackend double. Records every call."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def search(self, query, k, *, doc_types, as_of_min):
        self.calls.append((query, k, doc_types, as_of_min))
        return [SearchHit(chunk_id="a#0", source="om.pdf", section="S", as_of="2024-01-01", text="Rent is 2.")]


def _run(coro):
    return asyncio.run(coro)


async def _call(server, args):
    async with Client(server) as client:
        return await client.call_tool("search_corpus", args)


def _tool(server):
    async def go():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    return _run(go())


def test_tools_list_shows_search_corpus():
    tools = _tool(build_server(_Backend()))
    assert [t.name for t in tools] == ["search_corpus", "calculate", "property_metrics"]


def test_schema_has_the_bounded_fields():
    by_name = {t.name: t for t in _tool(build_server(_Backend()))}
    tool = by_name["search_corpus"]
    props = tool.input_schema["properties"]
    assert set(props) == {"query", "property", "doc_type", "as_of_min", "k"}
    assert props["query"]["minLength"] == 2 and props["query"]["maxLength"] == 200
    assert props["k"]["minimum"] == 1 and props["k"]["maximum"] == 8
    assert "pattern" in json.dumps(props["as_of_min"])
    assert "single_asset_om" in json.dumps(props["doc_type"])
    assert tool.input_schema["required"] == ["query"]
    assert tool.annotations.read_only_hint is True
    assert tool.description


def test_a_valid_call_returns_the_hit_json_and_passes_filters():
    backend = _Backend()
    result = _run(_call(build_server(backend), {"query": "rent", "doc_type": "listing", "as_of_min": "2024-01", "k": 3}))
    assert not result.is_error
    assert json.loads(result.content[0].text)[0]["chunk_id"] == "a#0"
    assert backend.calls == [("rent", 3, ("listing",), "2024-01")]


def test_property_biases_the_query_before_backend():
    backend = _Backend()
    result = _run(
        _call(
            build_server(backend),
            {"query": "asking price", "property": "20 Ohltown Rd", "k": 2},
        )
    )
    assert not result.is_error
    assert backend.calls == [("20 Ohltown Rd asking price", 2, None, None)]


@pytest.mark.parametrize(
    "args",
    [
        {"query": "rent", "k": 999},
        {"query": "x" * 5000},
        {"query": "r"},
        {"query": "rent", "as_of_min": "last year"},
        {"query": "rent", "doc_type": "../etc/passwd"},
    ],
)
def test_bad_arguments_are_rejected_before_the_backend(args):
    backend = _Backend()
    result = _run(_call(build_server(backend), args))
    assert result.is_error
    assert backend.calls == []


def test_forbidden_doc_type_is_denied_and_the_backend_is_not_called():
    backend = _Backend()
    server = build_server(backend, allowed_doc_types=("listing",))
    result = _run(_call(server, {"query": "rent", "doc_type": "fund_om"}))
    assert result.is_error
    assert DENIED in result.content[0].text
    assert backend.calls == []


def test_internal_doc_type_denied_by_default_allow_list():
    """P6.6: unset ALLOWED_DOC_TYPES excludes internal; denial text matches missing."""
    from src.corpus_mcp.config import Config

    backend = _Backend()
    allowed = Config.from_env({}).allowed_doc_types
    assert allowed is not None and "internal" not in allowed
    server = build_server(backend, allowed_doc_types=allowed)
    result = _run(_call(server, {"query": "comp memo", "doc_type": "internal"}))
    assert result.is_error
    assert DENIED in result.content[0].text
    assert backend.calls == []


def test_omitted_doc_type_is_limited_to_the_allow_list():
    backend = _Backend()
    server = build_server(backend, allowed_doc_types=("listing", "other"))
    _run(_call(server, {"query": "rent"}))
    assert backend.calls == [("rent", 5, ("listing", "other"), None)]


def test_extra_arguments_cannot_widen_access():
    backend = _Backend()
    server = build_server(backend, allowed_doc_types=("listing",))
    _run(_call(server, {"query": "rent", "allowed_doc_types": "fund_om"}))
    assert all(call[2] == ("listing",) for call in backend.calls)


def test_stdio_stdout_carries_only_json_rpc():
    """Spawns the fake entry, which shares `serve` with the real one. A stray print() breaks the parse."""
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "t", "version": "0"},
        },
    }
    note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "search_corpus", "arguments": {"query": "rent"}},
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "tests.corpus_mcp.fake_server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=ROOT,
        env=env,
    )
    watchdog = threading.Timer(60, proc.kill)
    watchdog.start()
    try:
        proc.stdin.write("".join(json.dumps(m) + "\n" for m in (init, note, call)))
        proc.stdin.flush()
        messages = []
        while 2 not in {m.get("id") for m in messages}:
            line = proc.stdout.readline()
            assert line, "server closed stdout early"
            messages.append(json.loads(line))
        proc.stdin.close()
        # A buffered print() reaches stdout at exit, so read to the end. It is not JSON and fails here.
        messages += [json.loads(line) for line in proc.stdout.read().splitlines() if line.strip()]
    finally:
        watchdog.cancel()
        proc.stdin.close()
        proc.wait(timeout=10)
        stderr = proc.stderr.read()
        proc.stderr.close()
    assert "starting, backend=fake" in stderr and "ready, waiting for JSON-RPC" in stderr
    assert all(m.get("jsonrpc") == "2.0" for m in messages)
    assert json.loads(messages[-1]["result"]["content"][0]["text"])[0]["chunk_id"] == "fake#0"


def _empty_built_index(path):
    """A Qdrant folder that was initialised and holds nothing: enough for the server to start."""
    from qdrant_client import QdrantClient

    QdrantClient(path=str(path)).close()
    return path


def test_real_main_writes_nothing_to_stdout_with_an_empty_index(tmp_path):
    """The real entry (not the fake one): a print() in `main` would reach stdout before it fails."""
    env = {**os.environ, "PYTHONPATH": str(ROOT), "CORPUS_INDEX_DIR": str(_empty_built_index(tmp_path / "idx"))}
    done = subprocess.run(
        [sys.executable, "-m", "src.corpus_mcp.server"],
        input="",
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=60,
    )
    assert done.stdout == ""
    assert "starting, backend=index" in done.stderr


def test_doc_type_literal_matches_the_index_vocabulary():
    """Tests may import `src.rag`; the server may not. This keeps the two lists equal."""
    from typing import get_args

    from src.corpus_mcp.server import DocType
    from src.rag.meta import DOC_TYPES

    assert get_args(DocType) == DOC_TYPES


class _Broken:
    def search(self, query, k, *, doc_types, as_of_min):
        raise RuntimeError("boom at C:\\secret\\index\\lock.db line 42")


def test_a_backend_failure_does_not_leak_paths_to_the_model():
    result = _run(_call(build_server(_Broken()), {"query": "rent"}))
    assert result.is_error
    text = result.content[0].text
    assert "secret" not in text and "lock.db" not in text and "RuntimeError" not in text
