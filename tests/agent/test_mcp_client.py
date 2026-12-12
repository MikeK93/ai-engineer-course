"""MCP client adapter against the fake-backend server entry (a real stdio subprocess)."""

import asyncio
import inspect
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.agent.adapters.mcp_client import McpStartError, McpTools, _format_mcp_exception
from src.agent.domain.ports import ToolPort

ROOT = Path(__file__).resolve().parents[2]
FAKE = [sys.executable, "-m", "tests.corpus_mcp.fake_server"]
# The fake server, plus a thread that exits the process when a sentinel file appears.
DIES_ON_FILE = [
    sys.executable,
    "-c",
    "import os, threading, time\n"
    "def watch():\n"
    "    while not os.path.exists(os.environ['KILL_FILE']):\n"
    "        time.sleep(0.05)\n"
    "    os._exit(1)\n"
    "threading.Thread(target=watch, daemon=True).start()\n"
    "import runpy; runpy.run_module('tests.corpus_mcp.fake_server', run_name='__main__')\n",
]


class _Clock:
    def now(self) -> float:
        return time.monotonic()


def _tools(command=FAKE, *, evidence_models=None, **env) -> McpTools:
    return McpTools(
        command,
        cwd=ROOT,
        env={"PYTHONPATH": str(ROOT), **env},
        clock=_Clock(),
        evidence_models=evidence_models,
    )


@pytest.fixture(scope="module")
def tools():
    client = _tools()
    client.start()
    yield client
    client.close()


def _deadline(seconds: float = 20.0) -> float:
    return time.monotonic() + seconds


def test_it_is_a_tool_port(tools):
    assert isinstance(tools, ToolPort)


def test_specs_come_from_the_server_not_from_the_agent(tools):
    written = json.loads((ROOT / "prompts" / "mcp" / "mcp-v1.json").read_text(encoding="utf-8"))
    functions = {s["function"]["name"]: s["function"] for s in tools.function_specs()}
    assert set(functions) == {"search_corpus", "calculate", "property_metrics"}
    assert functions["search_corpus"]["description"] == written["search_corpus"]["description"]
    assert set(functions["search_corpus"]["parameters"]["properties"]) == {
        "query",
        "property",
        "doc_type",
        "as_of_min",
        "k",
    }
    assert functions["calculate"]["description"] == written["calculate"]["description"]
    from src.agent.adapters.mcp_client import McpResult

    by_name = {spec.name: spec for spec in tools.tool_specs()}
    assert (by_name["search_corpus"].safe, by_name["search_corpus"].side_effect) == (True, False)
    # Without composition-root overlay, MCP result schemas stay opaque.
    assert by_name["search_corpus"].tool_result is McpResult
    assert by_name["search_corpus"].provides_evidence is False
    assert by_name["calculate"].tool_result is McpResult
    assert by_name["calculate"].provides_evidence is False
    assert by_name["calculate"].safe and not by_name["calculate"].side_effect
    assert by_name["property_metrics"].safe and not by_name["property_metrics"].side_effect


def test_evidence_models_overlay_agent_side_result_schema():
    from src.agent.adapters.mcp_client import McpResult
    from src.agent.tools.registry import evidence_result_models
    from src.agent.tools.search_corpus import SEARCH_CORPUS

    # Composition root sets the overlay after tools/list (constructor or set_evidence_models).
    client = _tools()
    client.start()
    try:
        remote = {spec.name for spec in client.tool_specs()}
        client.set_evidence_models(
            evidence_result_models([SEARCH_CORPUS] if SEARCH_CORPUS.name in remote else [])
        )
        by_name = {spec.name: spec for spec in client.tool_specs()}
        assert by_name["search_corpus"].tool_result is SEARCH_CORPUS.tool_result
        assert by_name["search_corpus"].provides_evidence is True
        assert by_name["calculate"].tool_result is McpResult
        assert by_name["calculate"].provides_evidence is False
    finally:
        client.close()


def test_mcp_calculate_matches_local_plain_text(tools):
    from src.agent.tools.local_tools import LocalTools

    local = LocalTools(None)
    for args in (
        {"expression": "120 - 45"},
        {"expression": "__import__('os')"},
    ):
        remote = tools.call("calculate", args, _deadline())
        assert remote == local.call("calculate", args, 0)

    metrics_ok = {"operation": "noi", "income": 120, "operating_expenses": 45}
    assert tools.call("property_metrics", metrics_ok, _deadline()) == local.call(
        "property_metrics", metrics_ok, 0
    )
    metrics_bad = {"operation": "cap_rate", "noi": 1, "price": 0}
    assert tools.call("property_metrics", metrics_bad, _deadline()) == local.call(
        "property_metrics", metrics_bad, 0
    )


def test_a_good_call_returns_the_hit_json(tools):
    outcome = tools.call("search_corpus", {"query": "rent"}, _deadline())
    assert outcome.status == "ok"
    assert json.loads(outcome.text)[0]["chunk_id"] == "fake#0"


def test_a_server_error_becomes_an_error_outcome(tools):
    outcome = tools.call("search_corpus", {"query": "rent", "k": 999}, _deadline())
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")


def test_a_passed_deadline_is_an_error_outcome_not_an_exception(tools):
    outcome = tools.call("search_corpus", {"query": "rent"}, time.monotonic() - 1)
    assert outcome.status == "error" and outcome.text.startswith("ERROR:")


def test_a_dead_connection_is_an_error_outcome_not_an_exception(tmp_path):
    kill = tmp_path / "kill"
    client = _tools(DIES_ON_FILE, KILL_FILE=str(kill))
    client.start()
    try:
        assert client.call("search_corpus", {"query": "rent"}, _deadline()).status == "ok"
        kill.write_text("x", encoding="utf-8")
        time.sleep(1.0)
        for _ in range(2):
            outcome = client.call("search_corpus", {"query": "rent"}, _deadline(10))
            assert outcome.status == "error" and outcome.text.startswith("ERROR:")
    finally:
        client.close()


def test_a_server_that_exits_at_start_is_reported_with_the_command_and_stderr():
    command = [sys.executable, "-c", "import sys; sys.stderr.write('boom: no index\\n'); sys.exit(3)"]
    client = _tools(command)
    with pytest.raises(McpStartError) as err:
        client.start()
    client.close()
    text = str(err.value)
    assert "-c" in text and "boom: no index" in text


def test_a_server_that_never_answers_times_out_with_a_clear_message():
    client = _tools([sys.executable, "-c", "import time; time.sleep(60)"])
    with pytest.raises(McpStartError) as err:
        client.start(timeout=1.0)
    client.close()
    assert "timed out" in str(err.value)
    assert not client._thread.is_alive()


def test_warm_up_runs_one_search_and_reports_a_failure():
    client = _tools()
    client.start()
    try:
        client.warm_up("search_corpus", {"query": "warm up", "k": 1})
        with pytest.raises(McpStartError) as err:
            client.warm_up("search_corpus", {"query": "warm up", "k": 999})
        assert "warm-up" in str(err.value)
    finally:
        client.close()


def test_warm_up_uses_long_default_deadline_for_cold_embedder():
    """First real search may load SentenceTransformer; 60s timed out with MCPError -32001."""
    default = inspect.signature(McpTools.warm_up).parameters["timeout"].default
    assert default >= 180.0

    client = _tools()
    client.start()
    seen: list[float] = []

    def capture(name, args, deadline):
        seen.append(deadline - client._clock.now())
        from src.agent.domain.types import ToolOutcome

        return ToolOutcome(text="[]", status="ok")

    try:
        client.call = capture  # type: ignore[method-assign]
        client.warm_up("search_corpus", {"query": "warm up", "k": 1})
        assert seen and seen[0] >= 180.0
    finally:
        client.close()


def test_call_surfaces_nested_mcp_exception_message():
    class Boom(Exception):
        code = -32001

        def __str__(self) -> str:
            return "Request 'tools/call' timed out"

    async def boom(*_a, **_k):
        raise Boom() from TimeoutError()

    client = _tools()
    client.start()
    try:
        client._client.call_tool = boom  # type: ignore[method-assign]
        outcome = client.call("search_corpus", {"query": "rent"}, _deadline())
        assert outcome.status == "error"
        assert "Boom(-32001: Request 'tools/call' timed out)" in outcome.text
        assert "TimeoutError" in outcome.text
    finally:
        client.close()


def test_format_mcp_exception_includes_code_message_and_cause():
    class FakeMcpError(Exception):
        def __init__(self, code: int, message: str):
            self.code = code
            super().__init__(code, message)

        def __str__(self) -> str:
            return self.args[1]

    try:
        raise FakeMcpError(-32001, "Request 'tools/call' timed out") from TimeoutError()
    except FakeMcpError as exc:
        text = _format_mcp_exception(exc)
    assert text == (
        "MCP call failed (FakeMcpError(-32001: Request 'tools/call' timed out); "
        "cause: TimeoutError)"
    )


def test_async_confirm_callback_is_awaited():
    seen: list[str] = []

    async def confirm(message: str) -> bool:
        seen.append(message)
        await asyncio.sleep(0)
        return True

    client = _tools()
    client.set_confirm(confirm)
    try:
        result = asyncio.run(client._elicit(None, SimpleNamespace(message="send the offer?")))
    finally:
        client.close()
        client._loop.close()
    assert seen == ["send the offer?"]
    assert result.action == "accept"


def test_acall_skips_result_and_returns_the_tool_text(tools):
    assert ".result(" not in inspect.getsource(McpTools.acall)
    outcome = asyncio.run(tools.acall("calculate", {"expression": "1+1"}, _deadline()))
    assert outcome.status == "ok"
    assert "2" in outcome.text


def test_close_stops_the_loop_thread_and_a_second_close_is_harmless():
    client = _tools()
    client.start()
    client.close()
    client.close()
    assert not client._thread.is_alive()
    assert client.call("search_corpus", {"query": "rent"}, _deadline()).status == "error"
