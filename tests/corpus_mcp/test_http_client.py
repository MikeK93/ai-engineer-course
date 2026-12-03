"""HTTP client round-trip: McpTools(url=...) and two clients on one streamable-HTTP server."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from src.agent.adapters.mcp_client import McpTools
from src.agent.app.wiring import open_mcp_http

ROOT = Path(__file__).resolve().parents[2]


class _Clock:
    def now(self) -> float:
        return time.monotonic()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_ready(proc: subprocess.Popen, needle: str, timeout: float = 30.0) -> None:
    assert proc.stderr is not None
    deadline = time.monotonic() + timeout
    chunks: list[str] = []
    while time.monotonic() < deadline:
        line = proc.stderr.readline()
        if line:
            chunks.append(line)
            if needle in line:
                return
            continue
        if proc.poll() is not None:
            break
        time.sleep(0.05)
    raise AssertionError(
        f"server not ready (exit={proc.poll()}).\nstderr:\n{''.join(chunks) or '(empty)'}"
    )


@pytest.fixture(scope="module")
def shared_http_url():
    port = _free_port()
    url = f"http://127.0.0.1:{port}/mcp"
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT),
        "CORPUS_MCP_TRANSPORT": "http",
        "CORPUS_MCP_HOST": "127.0.0.1",
        "CORPUS_MCP_PORT": str(port),
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "tests.corpus_mcp.fake_server"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_ready(proc, url)
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def test_mcp_tools_url_search_corpus(shared_http_url):
    client = McpTools(url=shared_http_url, clock=_Clock())
    client.start()
    try:
        outcome = client.call("search_corpus", {"query": "rent", "k": 1}, time.monotonic() + 20)
        assert outcome.status == "ok"
        assert json.loads(outcome.text)[0]["chunk_id"] == "fake#0"
        by_name = {spec.name: spec for spec in client.tool_specs()}
        assert set(by_name) == {"search_corpus", "calculate", "property_metrics"}
        assert by_name["search_corpus"].safe is True
    finally:
        client.close()


def test_two_clients_share_one_http_server(shared_http_url):
    a = open_mcp_http(shared_http_url, _Clock())
    b = open_mcp_http(shared_http_url, _Clock())
    try:
        oa = a.call("search_corpus", {"query": "alpha", "k": 1}, time.monotonic() + 20)
        ob = b.call("search_corpus", {"query": "beta", "k": 1}, time.monotonic() + 20)
        assert oa.status == "ok" and json.loads(oa.text)[0]["text"] == "alpha"
        assert ob.status == "ok" and json.loads(ob.text)[0]["text"] == "beta"
    finally:
        a.close()
        b.close()
