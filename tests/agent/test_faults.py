"""FAULTS env syntax and the fault-injecting ToolPort."""

import asyncio
import json

import pytest

from src.agent.adapters.faults import (
    FaultEntry,
    FaultPlan,
    FaultyTools,
    ServiceUnavailable,
    parse_faults,
)
from src.agent.domain.ports import ToolPort
from src.agent.domain.types import ToolOutcome


@pytest.mark.parametrize(
    ("env", "plan"),
    [
        ({}, FaultPlan((), None)),
        ({"FAULTS": "", "FAULT_FIRST_N": ""}, FaultPlan((), None)),
        (
            {"FAULTS": "timeout,503,429,schema,dupe"},
            FaultPlan(
                (
                    FaultEntry(None, "timeout"),
                    FaultEntry(None, "503"),
                    FaultEntry(None, "429"),
                    FaultEntry(None, "schema"),
                    FaultEntry(None, "dupe"),
                ),
                None,
            ),
        ),
        (
            {"FAULTS": "search_corpus:503", "FAULT_FIRST_N": "1"},
            FaultPlan((FaultEntry("search_corpus", "503"),), 1),
        ),
        (
            {"FAULTS": " search_corpus:schema , calculate:timeout ", "FAULT_FIRST_N": "2"},
            FaultPlan(
                (
                    FaultEntry("search_corpus", "schema"),
                    FaultEntry("calculate", "timeout"),
                ),
                2,
            ),
        ),
        ({"FAULTS": "429", "FAULT_FIRST_N": "0"}, FaultPlan((FaultEntry(None, "429"),), 0)),
    ],
)
def test_parse_faults_table(env: dict[str, str], plan: FaultPlan):
    assert parse_faults(env) == plan


def test_unknown_fault_is_rejected():
    with pytest.raises(ValueError, match="unknown fault"):
        parse_faults({"FAULTS": "500"})


class FrozenClock:
    def __init__(self, now: float) -> None:
        self._now = now

    def now(self) -> float:
        return self._now


class Inner:
    def __init__(self) -> None:
        self.calls = 0

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        return ToolOutcome(text="ok", status="ok")


def test_first_n_calls_fail_and_later_calls_succeed():
    inner = Inner()
    tools = FaultyTools(inner, parse_faults({"FAULTS": "503", "FAULT_FIRST_N": "2"}), FrozenClock(0.0))
    assert isinstance(tools, ToolPort)
    for _ in range(2):
        with pytest.raises(ServiceUnavailable) as raised:
            tools.call("search_corpus", {}, 10)
        assert raised.value.code == 503
    assert inner.calls == 0
    outcome = tools.call("search_corpus", {}, 10)
    assert outcome.status == "ok"
    assert outcome.text == "ok"
    assert inner.calls == 1


def test_timeout_sleeps_past_the_deadline_then_later_calls_succeed():
    slept: list[float] = []
    inner = Inner()
    tools = FaultyTools(
        inner,
        parse_faults({"FAULTS": "timeout", "FAULT_FIRST_N": "1"}),
        FrozenClock(10.0),
        sleep=slept.append,
    )
    with pytest.raises(TimeoutError):
        tools.call("search_corpus", {}, deadline=10.05)
    assert slept[0] > 0.05
    assert inner.calls == 0
    assert tools.call("search_corpus", {}, deadline=10.05).status == "ok"
    assert inner.calls == 1


def test_429_raises_service_unavailable():
    tools = FaultyTools(Inner(), parse_faults({"FAULTS": "429"}), FrozenClock(0.0))
    with pytest.raises(ServiceUnavailable) as raised:
        tools.call("calculate", {}, 5)
    assert raised.value.code == 429


def test_a_tool_specific_fault_does_not_fail_another_tool():
    inner = Inner()
    tools = FaultyTools(
        inner,
        parse_faults({"FAULTS": "search_corpus:503", "FAULT_FIRST_N": "1"}),
        FrozenClock(0.0),
    )
    assert tools.call("calculate", {}, 5).status == "ok"
    assert inner.calls == 1
    with pytest.raises(ServiceUnavailable):
        tools.call("search_corpus", {}, 5)
    assert inner.calls == 1


def test_schema_fault_is_a_schema_error():
    """The schema fault renames as_of inside the text `format_hits` produces."""
    from src.agent.core.diagnostics import diagnostics_tool_results
    from src.agent.core.executor import Executor
    from src.agent.domain.types import ToolCall
    from src.agent.tools.local_tools import LocalTools
    from src.agent.tools.search_corpus import SearchHit, format_hits

    hits = [
        SearchHit(
            chunk_id="html__doc#0",
            source="om.pdf",
            section="Summary",
            as_of="2024-01-01",
            text="Rent is 2.",
        ),
        SearchHit(
            chunk_id="html__doc#1",
            source="rent.pdf",
            section="Rent roll",
            as_of="2024-06-01",
            text="Twelve units.",
        ),
    ]
    formatted = format_hits(hits)
    payload = json.loads(formatted)
    assert isinstance(payload, list) and len(payload) == 2
    assert payload[0]["as_of"] == "2024-01-01"
    assert payload[1]["chunk_id"] == "html__doc#1"

    inner = LocalTools(lambda query, k: hits, metrics=False)
    assert inner.call("search_corpus", {"query": "rent", "k": 2}, deadline=30).text == formatted
    tools = FaultyTools(inner, parse_faults({"FAULTS": "schema"}), FrozenClock(0.0))
    executor = Executor(
        inner.args_models(),
        tools,
        FrozenClock(0.0),
        60,
    )
    executor.execute = diagnostics_tool_results(inner.tool_results())(executor.execute)
    outcome, _attempts = executor.execute(
        ToolCall(id="c1", name="search_corpus", arguments='{"query": "rent", "k": 2}')
    )
    assert outcome is not None
    assert outcome.status == "schema_error"
    assert outcome.text.startswith("ERROR: unexpected format")
    assert "missing field 'as_of'" in outcome.text
    assert outcome.text.strip() not in {"", "None"}


def test_dupe_calls_the_inner_tool_twice():
    inner = Inner()
    tools = FaultyTools(inner, parse_faults({"FAULTS": "dupe"}), FrozenClock(0.0))
    assert tools.call("search_corpus", {}, 5).text == "ok"
    assert inner.calls == 2


def test_dupe_ticket_leaves_one_ledger_record(tmp_path):
    from src.agent.adapters.jsonl_ledger import ListingsRequestJsonStore
    from src.agent.tools.ticket import request_more_details

    ledger = ListingsRequestJsonStore(tmp_path / "tickets.jsonl")

    class TicketPort:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            text = request_more_details(
                args["title"],
                args["body"],
                ledger=ledger,
                session_id="same-session",
            )
            return ToolOutcome(text=text, status="ok")

    tools = FaultyTools(TicketPort(), parse_faults({"FAULTS": "dupe"}), FrozenClock(0.0))
    outcome = tools.call(
        "request_more_details",
        {"title": "Rent roll", "body": "Buyer asked for the rent roll for 1028 Johnson Street."},
        5,
    )
    lines = (tmp_path / "tickets.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert outcome.text == "already_created"
    assert outcome.status == "ok"


class AsyncInner:
    def __init__(self) -> None:
        self.calls = 0

    async def acall(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        return ToolOutcome(text="ok", status="ok")


def test_async_timeout_sleeps_then_delegates():
    inner = AsyncInner()
    tools = FaultyTools(
        inner,
        parse_faults({"FAULTS": "timeout", "FAULT_FIRST_N": "1"}),
        FrozenClock(10.0),
    )
    flag = asyncio.Event()

    async def marker() -> None:
        await asyncio.sleep(0.01)
        flag.set()

    async def body() -> None:
        asyncio.create_task(marker())
        with pytest.raises(TimeoutError):
            await tools.acall("search_corpus", {}, deadline=10.05)
        assert flag.is_set()
        assert inner.calls == 0
        outcome = await tools.acall("search_corpus", {}, deadline=10.05)
        assert outcome.status == "ok"
        assert inner.calls == 1

    asyncio.run(body())
