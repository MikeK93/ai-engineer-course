"""Guard pause for `submit_offer`. A prompt line is not the guard."""

import json
from pathlib import Path

from src.agent.app.wiring import build_agent
from src.agent.core.guard import Guard
from src.agent.domain.types import ToolCall
from tests.agent.test_wiring import _Clock, _Once, _search


def test_confirm_pauses_with_an_empty_ledger_and_decline_keeps_it_empty(tmp_path: Path):
    ledger = tmp_path / "offers.jsonl"
    call = ToolCall(
        id="c1",
        name="submit_offer",
        arguments=json.dumps(
            {"property": "1028 Johnson Street", "price": 900000, "terms": "all cash"}
        ),
    )
    agent = build_agent(
        llm=_Once(call),
        search=_search,
        clock=_Clock(),
        environ={"AGENT_OFFERS_LEDGER": str(ledger)},
        prompt_version="v1",
        autonomy="confirm",
    )
    paused = agent.run("Submit an offer.")
    assert paused.stop == "confirm"
    assert not ledger.exists()
    assert "autonomy" not in paused.model_dump()
    declined = agent.resume(False)
    assert declined.tool_calls[0].status == "blocked"
    assert declined.tool_calls[0].result == "NOT DONE: submit_offer was not done. Do not retry."
    assert not ledger.exists()
    assert "autonomy" not in declined.model_dump()


def test_patching_guard_decide_to_allow_runs_the_tool_without_a_pause(tmp_path: Path, monkeypatch):
    """Without `ask`, confirm would not pause. Decline never happens; a line is written."""
    monkeypatch.setattr(Guard, "decide", lambda self, name: "allow")
    ledger = tmp_path / "offers.jsonl"
    call = ToolCall(
        id="c1",
        name="submit_offer",
        arguments=json.dumps(
            {"property": "1028 Johnson Street", "price": 900000, "terms": "all cash"}
        ),
    )
    agent = build_agent(
        llm=_Once(call),
        search=_search,
        clock=_Clock(),
        environ={"AGENT_OFFERS_LEDGER": str(ledger)},
        prompt_version="v1",
        autonomy="confirm",
    )
    trace = agent.run("Submit an offer.")
    assert trace.stop != "confirm"
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1


def test_auto_writes_one_line_without_confirm_asked(tmp_path: Path):
    ledger = tmp_path / "offers.jsonl"
    call = ToolCall(
        id="c1",
        name="submit_offer",
        arguments=json.dumps(
            {"property": "1028 Johnson Street", "price": 900000, "terms": "all cash"}
        ),
    )
    agent = build_agent(
        llm=_Once(call),
        search=_search,
        clock=_Clock(),
        environ={"AGENT_OFFERS_LEDGER": str(ledger)},
        prompt_version="v1",
        autonomy="auto",
    )
    trace = agent.run("Submit an offer.")
    assert trace.stop != "confirm"
    assert trace.confirm_asked == []
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1
    assert "autonomy" not in trace.model_dump()
