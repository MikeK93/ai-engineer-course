"""Streamable-HTTP serve: one fake-backend process answers search_corpus."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from mcp import Client

ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_ready(proc: subprocess.Popen, needle: str, timeout: float = 30.0) -> str:
    """Read stderr until `needle` appears or the process dies."""
    assert proc.stderr is not None
    deadline = time.monotonic() + timeout
    chunks: list[str] = []
    while time.monotonic() < deadline:
        line = proc.stderr.readline()
        if line:
            chunks.append(line)
            if needle in line:
                return "".join(chunks)
            continue
        if proc.poll() is not None:
            break
        time.sleep(0.05)
    raise AssertionError(
        f"server not ready (exit={proc.poll()}).\nstderr:\n{''.join(chunks) or '(empty)'}"
    )


@pytest.fixture
def http_fake_server():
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
        stderr = _wait_ready(proc, url)
        assert "streamable-http" in stderr
        yield url, proc
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def test_http_fake_server_answers_search_corpus(http_fake_server):
    url, proc = http_fake_server

    async def once() -> str:
        async with Client(url) as client:
            result = await client.call_tool("search_corpus", {"query": "rent", "k": 1})
            return "".join(block.text for block in result.content if getattr(block, "type", "") == "text")

    text = asyncio.run(once())
    assert json.loads(text)[0]["chunk_id"] == "fake#0"
    assert proc.poll() is None


def test_mcp_server_http_flag_sets_transport_and_logs_url(tmp_path):
    """`main.py mcp-server --http` listens; stderr names the URL. Empty index is enough to start."""
    from qdrant_client import QdrantClient

    index = tmp_path / "idx"
    QdrantClient(path=str(index)).close()
    port = _free_port()
    url = f"http://127.0.0.1:{port}/mcp"
    env = {**os.environ, "PYTHONPATH": str(ROOT), "CORPUS_INDEX_DIR": str(index)}
    proc = subprocess.Popen(
        [sys.executable, "main.py", "mcp-server", "--http", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        stderr = _wait_ready(proc, url, timeout=90)
        assert "streamable-http" in stderr
        assert proc.poll() is None
    finally:
        proc.terminate()
        try:
            out, _err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _err = proc.communicate(timeout=5)
        assert out == ""
