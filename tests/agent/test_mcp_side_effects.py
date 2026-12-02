"""P5.22: MCP write tools use server elicitation; the guard does not double-ask."""

import json
import sys
import time
from pathlib import Path

from src.agent.adapters.mcp_client import McpArgs, McpResult, McpTools
from src.agent.app.wiring import build_agent
from src.agent.core.guard import Guard
from src.agent.domain.types import Limits, LlmReply, ToolCall
from src.agent.tools.registry import ToolSpec

ROOT = Path(__file__).resolve().parents[2]
FAKE = [sys.executable, "-m", "tests.corpus_mcp.fake_server"]


class _Clock:
    def now(self) -> float:
        return time.monotonic()


class _CallOnce:
    """One tool call, then a final answer."""

    def __init__(self, name: str, args: dict) -> None:
        self._name = name
        self._args = args
        self.specs: list = []

    def chat(self, messages, specs):
        self.specs = list(specs or [])
        if any(message.role == "tool" for message in messages):
            return LlmReply(content="done", tool_calls=[], tokens_in=1, tokens_out=1)
        return LlmReply(
            content=None,
            tool_calls=[
                ToolCall(
                    id="c1",
                    name=self._name,
                    arguments=json.dumps(self._args),
                )
            ],
            tokens_in=1,
            tokens_out=1,
        )


def _write_client(tmp_path: Path, confirm) -> McpTools:
    client = McpTools(
        FAKE,
        cwd=ROOT,
        env={
            "PYTHONPATH": str(ROOT),
            "ENABLE_WRITE_TOOLS": "1",
            "ROLE": "writer",
            "CORPUS_LEDGER": str(tmp_path / "tickets.jsonl"),
            "CORPUS_AUDIT": str(tmp_path / "audit.jsonl"),
        },
        clock=_Clock(),
        confirm=confirm,
    )
    client.start()
    return client


def test_guard_allows_confirmed_by_server_under_confirm():
    guard = Guard(
        "confirm",
        {"request_more_details"},
        confirmed_by_server={"request_more_details"},
    )
    assert guard.decide("request_more_details") == "allow"


def test_guard_read_only_still_refuses_confirmed_by_server():
    guard = Guard(
        "read_only",
        {"request_more_details"},
        confirmed_by_server={"request_more_details"},
    )
    assert guard.decide("request_more_details") == "refuse"


def test_yes_writes_one_ledger_line_and_asks_once(tmp_path: Path):
    prompts: list[str] = []

    def confirm(message: str) -> bool:
        prompts.append(message)
        return True

    client = _write_client(tmp_path, confirm)
    try:
        assert "request_more_details" in {s.name for s in client.tool_specs()}
        llm = _CallOnce(
            "request_more_details",
            {"title": "Rent roll", "body": "Need it."},
        )
        agent = build_agent(
            llm=llm,
            mcp=client,
            prompt_version="v5",
            autonomy="confirm",
            calculate=False,
            metrics=False,
            limits=Limits(max_steps=4, max_seconds=60),
            environ={},
        )
        try:
            trace = agent.run("File a details request.")
        finally:
            agent.close()
        ledger = tmp_path / "tickets.jsonl"
        assert len(prompts) == 1
        assert "request_more_details" in prompts[0]
        assert ledger.is_file()
        assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1
        assert trace.stop != "confirm"
        assert any(c.name == "request_more_details" and c.status == "ok" for c in trace.tool_calls)
    finally:
        client.close()


def test_no_writes_nothing_and_asks_once(tmp_path: Path):
    prompts: list[str] = []

    def confirm(message: str) -> bool:
        prompts.append(message)
        return False

    client = _write_client(tmp_path, confirm)
    try:
        llm = _CallOnce(
            "request_more_details",
            {"title": "Rent roll", "body": "Need it."},
        )
        agent = build_agent(
            llm=llm,
            mcp=client,
            prompt_version="v5",
            autonomy="confirm",
            calculate=False,
            metrics=False,
            limits=Limits(max_steps=4, max_seconds=60),
            environ={},
        )
        try:
            trace = agent.run("File a details request.")
        finally:
            agent.close()
        assert len(prompts) == 1
        assert not (tmp_path / "tickets.jsonl").exists()
        assert trace.stop != "confirm"
        call = next(c for c in trace.tool_calls if c.name == "request_more_details")
        assert call.status == "error"
        assert "declined" in (call.result or "").lower()
    finally:
        client.close()


def test_read_only_blocks_before_elicit(tmp_path: Path):
    """Guard refuses before the MCP call; elicitation never runs."""
    prompts: list[str] = []

    def confirm(message: str) -> bool:
        prompts.append(message)
        return True

    client = _write_client(tmp_path, confirm)
    try:
        # Fake LLM still emits the write call; specs hide it but the executor/guard remain.
        agent = build_agent(
            llm=_CallOnce("request_more_details", {"title": "T", "body": "B"}),
            mcp=client,
            prompt_version="v5",
            autonomy="read_only",
            calculate=False,
            metrics=False,
            limits=Limits(max_steps=4, max_seconds=60),
            environ={},
        )
        try:
            assert "request_more_details" not in agent.tool_names
            trace = agent.run("File a details request.")
        finally:
            agent.close()
        assert prompts == []
        assert not (tmp_path / "tickets.jsonl").exists()
        call = next(c for c in trace.tool_calls if c.name == "request_more_details")
        assert call.result == "NOT DONE: request_more_details was not done. Do not retry."
    finally:
        client.close()


def test_wiring_skips_local_when_mcp_lists_writes():
    class _WriteMcp:
        def function_specs(self):
            empty = {"type": "object", "properties": {}}
            return [
                {
                    "type": "function",
                    "function": {
                        "name": "request_more_details",
                        "description": "FROM SERVER",
                        "parameters": empty,
                    },
                },
                {
                    "type": "function",
                    "function": {
                        "name": "submit_offer",
                        "description": "OFFER FROM SERVER",
                        "parameters": empty,
                    },
                },
            ]

        def tool_specs(self):
            return [
                ToolSpec(
                    name="request_more_details",
                    args_model=McpArgs,
                    tool_result=McpResult,
                    safe=False,
                    side_effect=True,
                ),
                ToolSpec(
                    name="submit_offer",
                    args_model=McpArgs,
                    tool_result=McpResult,
                    safe=False,
                    side_effect=True,
                ),
            ]

        def set_evidence_models(self, models) -> None:
            return None

        def call(self, name, args, deadline):
            from src.agent.domain.types import ToolOutcome

            return ToolOutcome(text="created", status="ok")

    llm = _CallOnce("request_more_details", {"title": "T", "body": "B"})
    agent = build_agent(
        llm=llm,
        mcp=_WriteMcp(),
        search=lambda q, k: [],
        prompt_version="v5",
        autonomy="confirm",
        calculate=False,
        metrics=False,
        limits=Limits(max_steps=2, max_seconds=10),
        environ={},
    )
    try:
        assert "request_more_details" in agent.tool_names
        assert "submit_offer" in agent.tool_names
        agent.run("x")
        shown = {s["function"]["name"] for s in llm.specs}
        assert shown == {"remember", "request_more_details", "submit_offer"}
        assert any(s["function"]["description"] == "FROM SERVER" for s in llm.specs)
    finally:
        agent.close()
