"""Composition root with a fake model. No network and no index."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.agent.adapters.llm_litellm import usd_cost
from src.agent.app.cli import agent_ask
from src.agent.app.config import PRICE_IN, PRICE_OUT
from src.agent.app.wiring import build_agent
from src.agent.domain.types import LlmReply, ToolCall
from src.agent.tools.search_corpus import SearchHit


class _Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def now(self) -> float:
        return self.t


class _Answer:
    def __init__(self) -> None:
        self.system = ""
        self.specs: list = []

    def chat(self, messages, specs):
        self.system = messages[0].content
        self.specs = specs
        if not any(message.role == "tool" for message in messages):
            return LlmReply(
                content=None,
                tool_calls=[ToolCall(id="c1", name="search_corpus", arguments='{"query": "price"}')],
                tokens_in=10,
                tokens_out=2,
            )
        return LlmReply(content="The price is 2.", tool_calls=[], tokens_in=8, tokens_out=3)


def _search(query: str, k: int) -> list[SearchHit]:
    return [
        SearchHit(
            chunk_id="html__doc#0",
            source="om.pdf",
            section="Summary",
            as_of="2024-01-01",
            text="The price is 2.",
        )
    ]


def test_one_question_prints_steps_and_the_answer(capsys):
    llm = _Answer()
    agent = build_agent(llm=llm, search=_search, clock=_Clock(), environ={}, prompt_version="v1")
    assert agent_ask("What is the price?", agent=agent) == 0
    out = capsys.readouterr().out
    assert "// STEP#1: model llm" in out
    assert "// STEP#2: tool search_corpus" in out
    assert "// STEP#3: model llm" in out
    assert "  Agent's head: Stop due to answer" in out
    assert "Agent > The price is 2." in out
    assert "You are a helpful real-estate assistant." in llm.system
    assert usd_cost(18, 5, PRICE_IN, PRICE_OUT) > 0


def test_each_question_gets_a_fresh_tool_deadline():
    clock = _Clock()
    llm = _Answer()
    agent = build_agent(llm=llm, search=_search, clock=clock, environ={}, prompt_version="v1")
    first = agent.run("What is the price?")
    clock.t = 10_000
    second = agent.run("What is the price?")
    assert first.stop == "answer"
    assert second.stop == "answer"
    assert second.tool_calls[0].status == "ok"
    assert second.usd == usd_cost(second.tokens_in, second.tokens_out, PRICE_IN, PRICE_OUT)


def test_prompt_v2_and_max_steps_come_from_the_environment():
    llm = _Answer()
    agent = build_agent(
        llm=llm,
        search=_search,
        clock=_Clock(),
        environ={"AGENT_PROMPT": "v2", "AGENT_MAX_STEPS": "2", "AGENT_CALCULATE": "off"},
    )
    trace = agent.run("What is the price?")
    assert "at most 2" in llm.system
    assert "calculate" not in [spec["function"]["name"] for spec in llm.specs]
    assert trace.stop == "max_steps"
    assert [step.kind for step in trace.steps] == ["model", "tool"]


def test_start_rereads_agent_max_steps_from_environ():
    """Task env must change limits even when the agent was built once for the whole eval."""

    class _AlwaysSearch:
        def chat(self, messages, specs):
            return LlmReply(
                content=None,
                tool_calls=[ToolCall(id="c1", name="search_corpus", arguments='{"query": "all"}')],
                tokens_in=1,
                tokens_out=1,
            )

    env = {"AGENT_MAX_STEPS": "6"}
    agent = build_agent(
        llm=_AlwaysSearch(),
        search=_search,
        clock=_Clock(),
        environ=env,
        prompt_version="v1",
    )
    env["AGENT_MAX_STEPS"] = "2"
    trace = agent.run("check all documents")
    assert trace.stop.startswith("max_steps")
    assert [step.kind for step in trace.steps] == ["model", "tool"]


def _agent_prompts() -> Path:
    return Path(__file__).resolve().parents[2] / "prompts" / "agent"


def _complete_prompt_numbers(root: Path) -> list[int]:
    numbers = []
    for system in root.glob("v*/system.txt"):
        name = system.parent.name
        if not (name.startswith("v") and name[1:].isdigit()):
            continue
        number = int(name[1:])
        if (root / f"tools-v{number}.json").is_file():
            numbers.append(number)
    return numbers


def _descriptions(specs: list) -> dict[str, str]:
    return {spec["function"]["name"]: spec["function"]["description"] for spec in specs}


def test_unset_prompt_loads_the_newest_pair_on_disk():
    root = _agent_prompts()
    version = f"v{max(_complete_prompt_numbers(root))}"
    llm = _Answer()
    build_agent(llm=llm, search=_search, clock=_Clock(), environ={}).run("What is the price?")
    assert llm.system == (root / version / "system.txt").read_text(encoding="utf-8").strip()
    tools = json.loads((root / f"tools-{version}.json").read_text(encoding="utf-8"))
    assert _descriptions(llm.specs)["request_more_details"] == tools["request_more_details"]["description"]


def test_newest_complete_pair_is_the_default_and_agent_prompt_selects_v1(tmp_path, monkeypatch):
    """A higher file that is only a system prompt, or only a tools file, is not a version."""
    root = tmp_path / "prompts" / "agent"
    root.mkdir(parents=True)
    tools = json.loads((_agent_prompts() / "tools-v1.json").read_text(encoding="utf-8"))
    (root / "v1").mkdir()
    (root / "v1" / "system.txt").write_text("V1 SYSTEM\n", encoding="utf-8")
    (root / "tools-v1.json").write_text(json.dumps(tools), encoding="utf-8")
    chosen = json.loads(json.dumps(tools))
    chosen["search_corpus"]["description"] = "V2 TOOL"
    (root / "v2").mkdir()
    (root / "v2" / "system.txt").write_text("V2 COMPLETE\n", encoding="utf-8")
    (root / "tools-v2.json").write_text(json.dumps(chosen), encoding="utf-8")
    (root / "v3").mkdir()
    (root / "v3" / "system.txt").write_text("V3 SYSTEM ONLY\n", encoding="utf-8")
    tools_only = json.loads(json.dumps(tools))
    tools_only["search_corpus"]["description"] = "TOOLS ONLY"
    (root / "tools-v4.json").write_text(json.dumps(tools_only), encoding="utf-8")
    monkeypatch.setattr("src.agent.app.wiring.ROOT", tmp_path)
    monkeypatch.setattr("src.agent.tools.registry._PROMPTS", root)

    llm = _Answer()
    build_agent(llm=llm, search=_search, clock=_Clock(), environ={}).run("What is the price?")
    assert llm.system == "V2 COMPLETE"
    assert _descriptions(llm.specs)["search_corpus"] == "V2 TOOL"

    pinned = _Answer()
    build_agent(llm=pinned, search=_search, clock=_Clock(), environ={"AGENT_PROMPT": "v1"}).run("What is the price?")
    assert pinned.system == "V1 SYSTEM"

    explicit = _Answer()
    build_agent(
        llm=explicit,
        search=_search,
        clock=_Clock(),
        environ={"AGENT_PROMPT": "v1"},
        prompt_version="v2",
    ).run("What is the price?")
    assert explicit.system == "V2 COMPLETE"


def test_build_agent_returns_search_json_without_tool_results(monkeypatch):
    from src.agent.core.executor import Executor

    seen: dict = {}

    class RecordingExecutor(Executor):
        def __init__(self, *args, **kwargs):
            seen["kwargs"] = kwargs
            super().__init__(*args, **kwargs)

    monkeypatch.setattr("src.agent.app.wiring.Executor", RecordingExecutor)
    agent = build_agent(llm=_Answer(), search=_search, clock=_Clock(), environ={}, prompt_version="v1")
    trace = agent.run("What is the price?")
    assert "tool_results" not in seen["kwargs"]
    assert trace.tool_calls[0].status == "ok"
    assert json.loads(trace.tool_calls[0].result) == [
        {
            "chunk_id": "html__doc#0",
            "source": "om.pdf",
            "section": "Summary",
            "as_of": "2024-01-01",
            "text": "The price is 2.",
        }
    ]


class _Once:
    def __init__(self, call: ToolCall) -> None:
        self.call = call

    def chat(self, messages, specs):
        if not any(message.role == "tool" for message in messages):
            return LlmReply(content=None, tool_calls=[self.call], tokens_in=1, tokens_out=1)
        return LlmReply(content="done", tool_calls=[], tokens_in=1, tokens_out=1)


def test_calculate_and_property_metrics_stay_plain_text():
    metrics = ToolCall(
        id="c1",
        name="property_metrics",
        arguments=json.dumps({"operation": "noi", "income": 120, "operating_expenses": 45}),
    )
    calc = ToolCall(id="c2", name="calculate", arguments=json.dumps({"expression": "120 - 45"}))
    for call, expected in ((metrics, "75"), (calc, "75")):
        agent = build_agent(llm=_Once(call), search=_search, clock=_Clock(), environ={}, prompt_version="v1")
        trace = agent.run("compute")
        assert trace.tool_calls[0].status == "ok"
        assert trace.tool_calls[0].result == expected


def test_read_only_drops_side_effect_tools_from_the_specs():
    hidden = _Answer()
    read_only = build_agent(
        llm=hidden,
        search=_search,
        clock=_Clock(),
        environ={},
        prompt_version="v1",
        autonomy="read_only",
    )
    read_only.run("What is the price?")
    hidden_names = [spec["function"]["name"] for spec in hidden.specs]
    assert "search_corpus" in hidden_names
    assert "request_more_details" not in hidden_names
    assert "submit_offer" not in hidden_names
    assert "request_more_details" not in read_only.tool_names
    assert "submit_offer" not in read_only.tool_names

    shown = _Answer()
    confirming = build_agent(
        llm=shown,
        search=_search,
        clock=_Clock(),
        environ={},
        prompt_version="v1",
        autonomy="confirm",
    )
    confirming.run("What is the price?")
    shown_names = [spec["function"]["name"] for spec in shown.specs]
    assert "request_more_details" in shown_names
    assert "submit_offer" in shown_names
    assert "request_more_details" in confirming.tool_names
    assert "submit_offer" in confirming.tool_names


def test_resume_no_blocks_the_ticket_and_skips_the_ledger(tmp_path, monkeypatch):
    def _stdin(*_args, **_kwargs):
        raise AssertionError("stdin")

    monkeypatch.setattr("builtins.input", _stdin)
    call = ToolCall(
        id="c1",
        name="request_more_details",
        arguments=json.dumps({"title": "Rent roll", "body": "Need it."}),
    )
    agent = build_agent(
        llm=_Once(call),
        search=_search,
        clock=_Clock(),
        environ={"TICKETS_PATH": str(tmp_path / "tickets.jsonl")},
        prompt_version="v1",
        autonomy="confirm",
    )
    paused = agent.run("File a details request.")
    assert paused.stop == "confirm"
    assert agent.pending is not None
    assert agent.pending.name == "request_more_details"
    assert agent.pending.args == {"title": "Rent roll", "body": "Need it."}
    assert paused.tool_calls == []
    assert not (tmp_path / "tickets.jsonl").exists()
    trace = agent.resume(False)
    assert trace.tool_calls[0].status == "blocked"
    assert trace.tool_calls[0].result == "NOT DONE: request_more_details was not done. Do not retry."
    assert trace.tool_calls[0].attempts == []
    assert not (tmp_path / "tickets.jsonl").exists()
    assert agent.pending is None


def test_default_autonomy_is_confirm_and_pauses_before_the_tool(tmp_path):
    call = ToolCall(
        id="c1",
        name="request_more_details",
        arguments=json.dumps({"title": "Rent roll", "body": "Need it."}),
    )
    agent = build_agent(
        llm=_Once(call),
        search=_search,
        clock=_Clock(),
        environ={"TICKETS_PATH": str(tmp_path / "tickets.jsonl")},
        prompt_version="v1",
    )
    trace = agent.run("File a details request.")
    assert "request_more_details" in agent.tool_names
    assert trace.stop == "confirm"
    assert trace.tool_calls == []
    assert agent.pending is not None
    assert not (tmp_path / "tickets.jsonl").exists()


def test_resume_yes_writes_one_ledger_line_and_a_later_no_does_not(tmp_path):
    call = ToolCall(
        id="c1",
        name="request_more_details",
        arguments=json.dumps({"title": "Rent roll", "body": "Need it."}),
    )
    ledger = tmp_path / "tickets.jsonl"
    agent = build_agent(
        llm=_Once(call),
        search=_search,
        clock=_Clock(),
        environ={"TICKETS_PATH": str(ledger)},
        prompt_version="v1",
        autonomy="confirm",
    )
    paused = agent.run("File a details request.")
    assert paused.stop == "confirm"
    allowed = agent.resume(True)
    assert allowed.tool_calls[0].status == "ok"
    assert allowed.tool_calls[0].result == "created"
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1
    paused = agent.run("File a details request.")
    assert paused.stop == "confirm"
    declined = agent.resume(False)
    assert declined.tool_calls[0].status == "blocked"
    assert declined.tool_calls[0].result.startswith("NOT DONE:")
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1


def test_calculate_can_be_omitted_from_the_specs():
    llm = _Answer()
    agent = build_agent(
        llm=llm,
        search=_search,
        clock=_Clock(),
        environ={"AGENT_CALCULATE": "off"},
        prompt_version="v1",
    )
    agent.run("What is the price?")
    names = [spec["function"]["name"] for spec in llm.specs]
    assert names == [
        "search_corpus",
        "property_metrics",
        "remember",
        "request_more_details",
        "submit_offer",
    ]
    assert agent.tool_names == {
        "search_corpus",
        "property_metrics",
        "remember",
        "request_more_details",
        "submit_offer",
    }


def test_resume_yes_writes_one_offer_line_and_no_leaves_the_ledger_empty(tmp_path):
    call = ToolCall(
        id="c1",
        name="submit_offer",
        arguments=json.dumps(
            {"property": "1028 Johnson Street", "price": 900000, "terms": "all cash"}
        ),
    )
    ledger = tmp_path / "offers.jsonl"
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
    assert paused.confirm_asked == [
        {
            "tool": "submit_offer",
            "args": {"property": "1028 Johnson Street", "price": 900000.0, "terms": "all cash"},
        }
    ]
    assert not ledger.exists()
    allowed = agent.resume(True)
    assert allowed.tool_calls[0].status == "ok"
    assert allowed.tool_calls[0].result == "created"
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1

    agent = build_agent(
        llm=_Once(call),
        search=_search,
        clock=_Clock(),
        environ={"AGENT_OFFERS_LEDGER": str(tmp_path / "offers-decline.jsonl")},
        prompt_version="v1",
        autonomy="confirm",
    )
    declined_ledger = tmp_path / "offers-decline.jsonl"
    paused = agent.run("Submit an offer.")
    blocked = agent.resume(False)
    assert blocked.tool_calls[0].status == "blocked"
    assert not declined_ledger.exists()


class _Hit:
    def __init__(self, text: str) -> None:
        self.chunk = {
            "chunk_id": "html__doc#0",
            "source": "om.pdf",
            "section": "Summary",
            "as_of": "2024-01-01",
            "text": text,
        }


class _OpenIndex:
    def __init__(self) -> None:
        self.queries: list[str] = []
        self.closed = False

    def search(self, query: str, k: int):
        self.queries.append(query)
        if query.startswith("boom"):
            raise RuntimeError("down")
        return [_Hit(query)]

    def close(self) -> None:
        self.closed = True


class _ByQuestion:
    """Two searches for `twice`, one search otherwise, then an answer."""

    def chat(self, messages, specs):
        question = next(message.content for message in messages if message.role == "user")
        done = [message for message in messages if message.role == "tool"]
        want = 2 if question == "twice" else 1
        if len(done) < want:
            n = len(done) + 1
            return LlmReply(
                content=None,
                tool_calls=[
                    ToolCall(
                        id=f"{question}-{n}",
                        name="search_corpus",
                        arguments=json.dumps({"query": f"{question}-{n}"}),
                    )
                ],
                tokens_in=1,
                tokens_out=1,
            )
        return LlmReply(content="done", tool_calls=[], tokens_in=1, tokens_out=1)


def _opener(opened: list[_OpenIndex]):
    def open_one() -> _OpenIndex:
        index = _OpenIndex()
        opened.append(index)
        return index

    return open_one


def test_one_question_that_searches_twice_opens_the_index_once():
    opened: list[_OpenIndex] = []
    agent = build_agent(
        llm=_ByQuestion(),
        opener=_opener(opened),
        clock=_Clock(),
        environ={},
        prompt_version="v1",
    )
    first = agent.run("twice")
    assert first.stop == "answer"
    assert [call.name for call in first.tool_calls] == ["search_corpus", "search_corpus"]
    assert len(opened) == 1
    assert opened[0].queries == ["twice-1", "twice-2"]
    assert opened[0].closed is False
    second = agent.run("second task")
    assert second.stop == "answer"
    assert len(opened) == 1
    assert opened[0].queries == ["twice-1", "twice-2", "second task-1"]
    assert opened[0].closed is False
    agent.close()
    assert opened[0].closed is True
    agent.reopen()
    assert len(opened) == 2
    assert opened[0].closed is True
    assert opened[1].closed is False
    agent.run("after reopen")
    assert opened[1].queries == ["after reopen-1"]
    assert len(opened) == 2
    agent.close()
    assert opened[1].closed is True


class _Recover:
    def chat(self, messages, specs):
        done = [message for message in messages if message.role == "tool"]
        if not done:
            query = "boom-1"
        elif len(done) == 1:
            query = "rent"
        else:
            return LlmReply(content="recovered", tool_calls=[], tokens_in=1, tokens_out=1)
        return LlmReply(
            content=None,
            tool_calls=[ToolCall(id=f"c{len(done) + 1}", name="search_corpus", arguments=json.dumps({"query": query}))],
            tokens_in=1,
            tokens_out=1,
        )


def test_a_search_error_does_not_close_or_reopen_the_index():
    opened: list[_OpenIndex] = []
    agent = build_agent(
        llm=_Recover(),
        opener=_opener(opened),
        clock=_Clock(),
        environ={},
        prompt_version="v1",
    )
    trace = agent.run("recover")
    assert len(opened) == 1
    assert opened[0].closed is False
    assert opened[0].queries == ["boom-1", "rent"]
    assert trace.tool_calls[0].status == "error"
    assert trace.tool_calls[0].result.startswith("ERROR:")
    assert trace.tool_calls[1].status == "ok"
    assert trace.stop == "answer"
    agent.close()


def test_eval_of_many_tasks_uses_one_agent_and_closes_it(monkeypatch, tmp_path):
    from main import cmd_agent_eval
    from src.agent.domain.trace import Trace

    built = []

    class _Agent:
        def __init__(self) -> None:
            self.tool_names = {"search_corpus", "calculate", "property_metrics"}
            self.runs = 0
            self.closed = False

        def run(self, question: str) -> Trace:
            self.runs += 1
            return Trace(question=question, answer="hello", stop="answer")

        def close(self) -> None:
            self.closed = True

    def factory(**_kwargs):
        agent = _Agent()
        built.append(agent)
        return agent

    def runs(tag, root=None):
        assert tag == "open-once"
        return tmp_path

    class _Mcp:
        def set_confirm(self, confirm) -> None:
            return None

        def close(self) -> None:
            built.append("mcp_closed")

    def real_open():
        raise AssertionError("the eval opened a real index")

    monkeypatch.setattr("src.agent.app.wiring.open_mcp", lambda **_k: _Mcp())
    monkeypatch.setattr("src.agent.app.wiring.build_agent", factory)
    monkeypatch.setattr("src.agent.adapters.corpus_search.open_index", real_open)
    monkeypatch.setattr("src.agent.adapters.trace_files.runs_dir", runs)
    with pytest.raises(SystemExit) as caught:
        cmd_agent_eval(SimpleNamespace(only="a09,a10", repeat=1, tag="open-once", mcp_url=None))
    assert caught.value.code == 0
    assert len(built) == 2
    assert built[0].runs == 2
    assert built[0].closed is True
    assert built[1] == "mcp_closed"
    assert (tmp_path / "a09-r1.json").is_file()
    assert (tmp_path / "a10-r1.json").is_file()


def test_agent_eval_resumes_with_the_task_confirm(monkeypatch, tmp_path):
    from main import cmd_agent_eval
    from src.agent.domain.trace import StepRecord, Trace

    answers: list[bool] = []

    class _Agent:
        tool_names = {"search_corpus", "calculate", "property_metrics", "request_more_details"}

        def run(self, question: str) -> Trace:
            return Trace(
                question=question,
                answer=None,
                stop="confirm",
                steps=[
                    StepRecord(
                        index=1,
                        kind="confirm",
                        name="request_more_details",
                        args={"title": "Rent roll"},
                    )
                ],
                confirm_asked=[{"tool": "request_more_details", "args": {"title": "Rent roll"}}],
            )

        def resume(self, allowed: bool) -> Trace:
            answers.append(allowed)
            return Trace(
                question="q",
                answer="no ticket",
                stop="answer",
                steps=[
                    StepRecord(
                        index=1,
                        kind="confirm",
                        name="request_more_details",
                        args={"title": "Rent roll"},
                    ),
                    StepRecord(index=2, kind="tool", name="request_more_details"),
                ],
                confirm_asked=[{"tool": "request_more_details", "args": {"title": "Rent roll"}}],
            )

        def close(self) -> None:
            return None

    class _Mcp:
        def set_confirm(self, confirm) -> None:
            return None

        def close(self) -> None:
            return None

    def real_open():
        raise AssertionError("the eval opened a real index")

    monkeypatch.setattr("src.agent.app.wiring.open_mcp", lambda **_k: _Mcp())
    monkeypatch.setattr("src.agent.app.wiring.build_agent", lambda **_kwargs: _Agent())
    monkeypatch.setattr("src.agent.adapters.corpus_search.open_index", real_open)
    monkeypatch.setattr("src.agent.adapters.trace_files.runs_dir", lambda tag, root=None: tmp_path)
    with pytest.raises(SystemExit) as caught:
        cmd_agent_eval(
            SimpleNamespace(only="a09", repeat=1, tag="scripted", autonomy="confirm", mcp_url=None)
        )
    assert caught.value.code == 0
    assert answers == [False]
    saved = json.loads((tmp_path / "a09-r1.json").read_text(encoding="utf-8"))
    assert any(step["kind"] == "confirm" for step in saved["steps"])


def _instant_pause(monkeypatch) -> None:
    """The policy still asks to sleep. This test does not wait out the backoff."""
    monkeypatch.setattr("src.agent.core.retry.time.sleep", lambda _delay: None)


def test_fault_first_n_succeeds_on_the_second_call(monkeypatch):
    _instant_pause(monkeypatch)
    agent = build_agent(
        llm=_Answer(),
        search=_search,
        clock=_Clock(),
        environ={"FAULTS": "503", "FAULT_FIRST_N": "1"},
        prompt_version="v1",
    )
    trace = agent.run("What is the price?")
    call = trace.tool_calls[0]
    assert call.status == "ok"
    assert [item.attempt for item in call.attempts] == [1, 2]
    assert [item.error_class for item in call.attempts] == ["ServiceUnavailable", None]
    assert json.loads(call.result)[0]["text"] == "The price is 2."


def test_always_failing_503_is_three_attempts_and_unavailable(monkeypatch):
    _instant_pause(monkeypatch)
    agent = build_agent(
        llm=_Answer(),
        search=_search,
        clock=_Clock(),
        environ={"FAULTS": "503"},
        prompt_version="v1",
    )
    trace = agent.run("What is the price?")
    call = trace.tool_calls[0]
    assert call.status == "error"
    assert [item.attempt for item in call.attempts] == [1, 2, 3]
    assert call.result.startswith("ERROR:")
    assert "unavailable" in call.result


def test_side_effect_spec_is_not_retried(monkeypatch):
    from src.agent.tools.search_corpus import SEARCH_CORPUS

    _instant_pause(monkeypatch)
    monkeypatch.setattr(
        "src.agent.tools.local_tools.SEARCH_CORPUS",
        SEARCH_CORPUS.model_copy(update={"safe": False, "side_effect": True}),
    )
    agent = build_agent(
        llm=_Answer(),
        search=_search,
        clock=_Clock(),
        environ={"FAULTS": "503"},
        prompt_version="v1",
        autonomy="auto",
    )
    trace = agent.run("What is the price?")
    call = trace.tool_calls[0]
    assert call.status == "error"
    assert [item.attempt for item in call.attempts] == [1]
    assert call.attempts[0].error_class == "ServiceUnavailable"
    assert "unavailable" not in call.result


class _FakeMcp:
    """Stands in for `McpTools`: the server's specs, a recorded call, and a close counter.

    By default lists only `search_corpus` (P5.7-era tests). Pass `pure=True` for the
    P5.12 surface (`calculate` and `property_metrics` on the same server).
    """

    def __init__(self, *, pure: bool = False) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.closed = 0
        self._pure = pure
        self.evidence_models: dict = {}

    def set_evidence_models(self, models) -> None:
        self.evidence_models = dict(models)

    def function_specs(self):
        schema = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
        specs = [
            {
                "type": "function",
                "function": {"name": "search_corpus", "description": "FROM THE SERVER", "parameters": schema},
            }
        ]
        if self._pure:
            calc = {
                "type": "object",
                "properties": {"expression": {"type": "string"}},
                "required": ["expression"],
            }
            metrics = {"type": "object", "properties": {"operation": {"type": "string"}}, "required": ["operation"]}
            specs.extend(
                [
                    {
                        "type": "function",
                        "function": {
                            "name": "calculate",
                            "description": "CALC FROM THE SERVER",
                            "parameters": calc,
                        },
                    },
                    {
                        "type": "function",
                        "function": {
                            "name": "property_metrics",
                            "description": "METRICS FROM THE SERVER",
                            "parameters": metrics,
                        },
                    },
                ]
            )
        return specs

    def tool_specs(self):
        from src.agent.adapters.mcp_client import McpArgs, McpResult
        from src.agent.tools.registry import ToolSpec
        from src.agent.tools.search_corpus import SearchHits

        specs = [
            ToolSpec(
                name="search_corpus",
                args_model=McpArgs,
                tool_result=SearchHits,
                safe=True,
                side_effect=False,
                untrusted=True,
                provides_evidence=True,
            )
        ]
        if self._pure:
            specs.extend(
                [
                    ToolSpec(
                        name="calculate", args_model=McpArgs, tool_result=McpResult, safe=True, side_effect=False
                    ),
                    ToolSpec(
                        name="property_metrics",
                        args_model=McpArgs,
                        tool_result=McpResult,
                        safe=True,
                        side_effect=False,
                    ),
                ]
            )
        return specs

    def call(self, name, args, deadline):
        from src.agent.domain.types import ToolOutcome
        from src.agent.tools.search_corpus import SearchHit, format_hits

        self.calls.append((name, args))
        if name == "calculate":
            return ToolOutcome(text="2", status="ok")
        if name == "property_metrics":
            return ToolOutcome(text="75", status="ok")
        hit = SearchHit(
            chunk_id="fake#0",
            source="fake.html",
            section="",
            as_of="2026-01-01",
            text="rent",
        )
        return ToolOutcome(text=format_hits([hit]), status="ok")

    def close(self) -> None:
        self.closed += 1


class _TwoCalls:
    def __init__(self) -> None:
        self.specs: list = []

    def chat(self, messages, specs):
        self.specs = specs
        if any(message.role == "tool" for message in messages):
            return LlmReply(content="Done.", tool_calls=[], tokens_in=1, tokens_out=1)
        calls = [
            ToolCall(id="c1", name="search_corpus", arguments='{"query": "rent"}'),
            ToolCall(id="c2", name="calculate", arguments='{"expression": "1+1"}'),
        ]
        return LlmReply(content=None, tool_calls=calls, tokens_in=1, tokens_out=1)


def test_build_agent_overlays_evidence_from_mcp_list_intersect_local_specs():
    """Evidence models come from listed MCP names ∩ local provides_evidence specs."""
    from src.agent.tools.search_corpus import SEARCH_CORPUS

    mcp = _FakeMcp()
    build_agent(llm=_Answer(), mcp=mcp, clock=_Clock(), environ={}, prompt_version="v1")
    assert mcp.evidence_models == {SEARCH_CORPUS.name: SEARCH_CORPUS.tool_result}


def test_build_agent_evidence_overlay_omits_tools_absent_from_mcp_list():
    """A local evidence tool that the server does not list must not be overlaid."""
    from src.agent.adapters.mcp_client import McpArgs, McpResult
    from src.agent.tools.registry import ToolSpec

    class _NoSearch(_FakeMcp):
        def function_specs(self):
            return [
                {
                    "type": "function",
                    "function": {
                        "name": "calculate",
                        "description": "calc",
                        "parameters": {
                            "type": "object",
                            "properties": {"expression": {"type": "string"}},
                            "required": ["expression"],
                        },
                    },
                }
            ]

        def tool_specs(self):
            return [
                ToolSpec(
                    name="calculate",
                    args_model=McpArgs,
                    tool_result=McpResult,
                    safe=True,
                    side_effect=False,
                )
            ]

    mcp = _NoSearch()
    build_agent(llm=_Answer(), mcp=mcp, clock=_Clock(), environ={}, prompt_version="v1")
    assert mcp.evidence_models == {}


def test_search_goes_over_mcp_and_the_other_tools_stay_local():
    mcp, llm = _FakeMcp(), _TwoCalls()
    agent = build_agent(llm=llm, mcp=mcp, clock=_Clock(), environ={}, prompt_version="v1")
    trace = agent.run("Rent?")
    assert [(c.name, c.status, c.transport) for c in trace.tool_calls] == [
        ("search_corpus", "ok", "mcp"),
        ("calculate", "ok", None),
    ]
    assert mcp.calls == [("search_corpus", {"query": "rent"})]
    names = [spec["function"]["name"] for spec in llm.specs]
    assert names == [
        "search_corpus",
        "calculate",
        "property_metrics",
        "remember",
        "request_more_details",
        "submit_offer",
    ]
    assert llm.specs[0]["function"]["description"] == "FROM THE SERVER"
    assert agent.tool_names == set(names)


def test_pure_tools_go_over_mcp_when_the_server_lists_them():
    mcp, llm = _FakeMcp(pure=True), _TwoCalls()
    agent = build_agent(llm=llm, mcp=mcp, clock=_Clock(), environ={}, prompt_version="v1")
    trace = agent.run("Rent?")
    assert [(c.name, c.status, c.transport) for c in trace.tool_calls] == [
        ("search_corpus", "ok", "mcp"),
        ("calculate", "ok", "mcp"),
    ]
    assert mcp.calls == [
        ("search_corpus", {"query": "rent"}),
        ("calculate", {"expression": "1+1"}),
    ]
    names = [spec["function"]["name"] for spec in llm.specs]
    assert names == [
        "search_corpus",
        "calculate",
        "property_metrics",
        "remember",
        "request_more_details",
        "submit_offer",
    ]
    assert llm.specs[1]["function"]["description"] == "CALC FROM THE SERVER"
    assert agent.tool_names == set(names)


def test_faults_wrap_the_mcp_port_and_the_same_retry_applies():
    mcp = _FakeMcp()
    agent = build_agent(
        llm=_TwoCalls(),
        mcp=mcp,
        clock=_Clock(),
        environ={"FAULTS": "search_corpus:503", "FAULT_FIRST_N": "1"},
        prompt_version="v1",
    )
    call = agent.run("Rent?").tool_calls[0]
    assert call.status == "ok"
    assert [a.error_class for a in call.attempts] == ["ServiceUnavailable", None]
    assert len(mcp.calls) == 1


def test_session_close_does_not_close_mcp_the_caller_owns():
    mcp = _FakeMcp()
    agent = build_agent(llm=_TwoCalls(), mcp=mcp, clock=_Clock(), environ={}, prompt_version="v1")
    agent.close()
    assert mcp.closed == 0


def test_build_agent_without_mcp_does_not_spawn(monkeypatch):
    from src.agent.app import wiring

    def boom(*_args, **_kwargs):
        raise AssertionError("build_agent must not start MCP")

    monkeypatch.setattr(wiring, "open_mcp_stdio", boom)
    monkeypatch.setattr(wiring, "open_mcp_http", boom)
    monkeypatch.setattr(wiring, "open_mcp", boom)
    monkeypatch.setattr(wiring, "McpTools", boom)
    agent = build_agent(llm=_Answer(), search=_search, clock=_Clock(), environ={}, prompt_version="v1")
    assert "search_corpus" in agent.tool_names


def test_open_mcp_stdio_warms_up_then_returns_the_client(monkeypatch, caplog):
    from src.agent.app import wiring

    events: list[str] = []

    class _Started(_FakeMcp):
        def __init__(self, command, *, cwd, env, clock, confirm=None):
            super().__init__()
            events.append(f"env={sorted(env)}")

        def start(self, timeout=60.0):
            events.append("start")

        def warm_up(self, name, args):
            events.append(f"warm_up {name}")

    monkeypatch.setattr(wiring, "McpTools", _Started)
    with caplog.at_level("INFO", logger="agent.mcp"):
        client = wiring.open_mcp_stdio(
            {"CORPUS_INDEX_DIR": "idx", "OPENROUTER_API_KEY": "secret"}, _Clock()
        )
    assert events == ["env=['CORPUS_INDEX_DIR', 'PYTHONPATH']", "start", "warm_up search_corpus"]
    assert isinstance(client, _Started)
    # Evidence overlay is session-owned (build_agent), not closed-world at open_mcp.
    assert client.evidence_models == {}
    joined = "\n".join(caplog.messages)
    assert "starting stdio MCP" in joined
    assert "warm-up search_corpus starting" in joined
    assert "warm-up done" in joined


def test_open_mcp_http_logs_connect_and_warm_up(monkeypatch, caplog):
    from src.agent.app import wiring

    class _Http(_FakeMcp):
        def __init__(self, command=None, *, cwd=None, env=None, clock, url=None, confirm=None):
            super().__init__()

        def start(self, timeout=60.0):
            pass

        def warm_up(self, name, args):
            pass

    monkeypatch.setattr(wiring, "McpTools", _Http)
    with caplog.at_level("INFO", logger="agent.mcp"):
        wiring.open_mcp_http("http://127.0.0.1:8000/mcp", _Clock())
    joined = "\n".join(caplog.messages)
    assert "connecting to MCP_URL http://127.0.0.1:8000/mcp" in joined
    assert "warm-up search_corpus starting" in joined
    assert "warm-up done" in joined


def test_a_failed_warm_up_closes_the_client_and_raises(monkeypatch):
    from src.agent.app import wiring

    made: list = []

    class _Fails(_FakeMcp):
        def __init__(self, command, *, cwd, env, clock, confirm=None):
            super().__init__()
            made.append(self)

        def start(self, timeout=60.0):
            pass

        def warm_up(self, name, args):
            raise RuntimeError("warm-up failed")

    monkeypatch.setattr(wiring, "McpTools", _Fails)
    with pytest.raises(RuntimeError, match="warm-up failed"):
        wiring.open_mcp_stdio({}, _Clock())
    assert made[0].closed == 1


def test_open_mcp_prefers_url_and_does_not_spawn(monkeypatch):
    from src.agent.app import wiring

    events: list[str] = []

    def boom(*_a, **_k):
        raise AssertionError("stdio spawn must not run when MCP_URL is set")

    class _Http(_FakeMcp):
        def __init__(self, command=None, *, cwd=None, env=None, clock, url=None, confirm=None):
            super().__init__()
            events.append(f"url={url}")

        def start(self, timeout=60.0):
            events.append("start")

        def warm_up(self, name, args):
            events.append(f"warm_up {name}")

    monkeypatch.setattr(wiring, "open_mcp_stdio", boom)
    monkeypatch.setattr(wiring, "McpTools", _Http)
    client = wiring.open_mcp({"MCP_URL": "http://127.0.0.1:8000/mcp"}, _Clock())
    assert events == ["url=http://127.0.0.1:8000/mcp", "start", "warm_up search_corpus"]
    assert isinstance(client, _Http)


def test_open_mcp_falls_back_to_stdio_when_url_unset(monkeypatch):
    from src.agent.app import wiring

    called: list[str] = []

    def fake_stdio(env=None, clock=None, confirm=None):
        called.append("stdio")
        return _FakeMcp()

    monkeypatch.setattr(wiring, "open_mcp_stdio", fake_stdio)
    client = wiring.open_mcp({}, _Clock())
    assert called == ["stdio"]
    assert isinstance(client, _FakeMcp)


def test_session_arun_returns_a_trace_with_stop():
    class AsyncAnswer:
        def __init__(self) -> None:
            self.calls = 0

        def chat(self, messages, specs):
            raise AssertionError("sync chat")

        async def achat(self, messages, specs):
            self.calls += 1
            if self.calls == 1:
                return LlmReply(
                    content=None,
                    tool_calls=[ToolCall(id="c1", name="search_corpus", arguments='{"query": "price"}')],
                    tokens_in=1,
                    tokens_out=1,
                )
            return LlmReply(content="The price is 2.", tool_calls=[], tokens_in=1, tokens_out=1)

    agent = build_agent(
        llm=AsyncAnswer(),
        search=_search,
        clock=_Clock(),
        environ={},
        prompt_version="v1",
        use_critic=False,
    )
    trace = asyncio.run(agent.arun("What is the price?"))
    assert trace.stop == "answer"
    assert trace.answer == "The price is 2."
    assert trace.tool_calls[0].status == "ok"
