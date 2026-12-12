"""Console trace: one block per step, with the tool result under that step."""

import json
import sys

import pytest

from src.agent.app.cli import ROOT, _chunk_ids, agent_ask, agent_lint, confirm_cli
from src.agent.domain.trace import StepRecord, ToolCallRecord, Trace
from src.agent.domain.types import LlmReply, ToolCall

_TICKET_TITLE = "Financial details for 1028 Johnson Street"
_TICKET_BODY = "Need the rent roll and expenses for 1028 Johnson Street."
_ASK = "Create request to get more of finantial details for 1028 Johnson Street"


def _newest_complete_prompt() -> str:
    root = ROOT / "prompts" / "agent"
    numbers = []
    for system in root.glob("v*/system.txt"):
        name = system.parent.name
        if name.startswith("v") and name[1:].isdigit() and (root / f"tools-v{name[1:]}.json").is_file():
            numbers.append(int(name[1:]))
    return f"v{max(numbers)}"


class _FixedTrace:
    def __init__(self, trace: Trace) -> None:
        self._trace = trace

    def run(self, question: str) -> Trace:
        return self._trace


def _call(name: str, status: str, ms: int, result: str, step: int = 1) -> ToolCallRecord:
    return ToolCallRecord(step=step, name=name, args={}, status=status, ms=ms, result=result)


def test_search_then_answer_prints_the_tool_result_under_its_step(capsys):
    result = json.dumps(
        [
            {
                "chunk_id": "html__doc#0",
                "source": "om.pdf",
                "section": "Summary",
                "as_of": "2024-01-01",
                "text": "The asking price is $1,189,000.",
            },
            {
                "chunk_id": "html__doc#1",
                "source": "rent.pdf",
                "section": "Rent roll",
                "as_of": "2024-01-01",
                "text": "Twelve units.",
            },
        ]
    )
    body = [
        "html__doc#0 | om.pdf | Summary | as_of 2024-01-01",
        "The asking price is $1,189,000.",
        "",
        "html__doc#1 | rent.pdf | Rent roll | as_of 2024-01-01",
        "Twelve units.",
    ]
    trace = Trace(
        question="What is the asking price?",
        answer="The asking price is $1,189,000.",
        stop="answer",
        steps=[
            StepRecord(index=1, kind="model", name="llm"),
            StepRecord(index=2, kind="tool", name="search_corpus"),
            StepRecord(index=3, kind="model", name="llm"),
        ],
        tool_calls=[_call("search_corpus", "ok", 15, result)],
    )
    assert agent_ask("What is the asking price?", agent=_FixedTrace(trace)) == 0
    expected = "\n".join(
        [
            "// AGENT TRACE:",
            "// STEP#1: model llm",
            "// STEP#2: tool search_corpus [ok] search_corpus (15ms)",
            *[f"    {line}" for line in body],
            "// STEP#3: model llm",
            "  Agent's head: Stop due to answer",
            "Agent > The asking price is $1,189,000.",
            "",
        ]
    )
    assert capsys.readouterr().out == expected


def test_tool_calls_attach_in_order_and_a_missing_call_prints_the_step_only(capsys):
    trace = Trace(
        question="q",
        answer=None,
        stop="max_steps",
        steps=[
            StepRecord(index=1, kind="model", name="llm"),
            StepRecord(index=2, kind="tool", name="calculate"),
            StepRecord(index=3, kind="model", name="llm"),
            StepRecord(index=4, kind="tool", name="search_corpus"),
            StepRecord(index=5, kind="tool", name="property_metrics"),
        ],
        tool_calls=[
            _call("search_corpus", "ok", 10, "first hit", step=1),
            _call("calculate", "error", 2, "", step=3),
        ],
    )
    assert agent_ask("q", agent=_FixedTrace(trace)) == 0
    assert capsys.readouterr().out == (
        "// AGENT TRACE:\n"
        "// STEP#1: model llm\n"
        "// STEP#2: tool calculate [ok] search_corpus (10ms)\n"
        "    first hit\n"
        "// STEP#3: model llm\n"
        "// STEP#4: tool search_corpus [error] calculate (2ms)\n"
        "// STEP#5: tool property_metrics\n"
        "  Agent's head: Stop due to max_steps\n"
        "Agent > \n"
    )


def test_confirm_cli_accepts_only_y_or_yes(monkeypatch, capsys):
    answers = iter(["y", "", "N", "yes", "yeah"])
    prompts: list[str] = []

    def answer(prompt: str) -> str:
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", answer)
    args = {"title": "Rent roll", "body": "Need it."}
    assert confirm_cli("request_more_details", args) is True
    assert confirm_cli("request_more_details", args) is False
    assert confirm_cli("request_more_details", args) is False
    assert confirm_cli("request_more_details", args) is True
    assert confirm_cli("request_more_details", args) is False
    assert prompts == ["  Allow? [y/N] "] * 5
    assert "request_more_details" in capsys.readouterr().out


def test_cmd_agent_passes_autonomy_and_asks_when_the_run_pauses(monkeypatch, capsys):
    from types import SimpleNamespace

    from main import cmd_agent

    seen: dict = {}

    class _Agent:
        def __init__(self) -> None:
            self.pending = SimpleNamespace(
                name="request_more_details",
                args={"title": "Rent roll", "body": "Need it."},
            )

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
                        args={"title": "Rent roll", "body": "Need it."},
                    )
                ],
            )

        def resume(self, allowed: bool) -> Trace:
            seen["allowed"] = allowed
            return Trace(question="Hello", answer="ok", stop="answer")

        def close(self) -> None:
            return None

    class _Mcp:
        def close(self) -> None:
            seen["mcp_closed"] = seen.get("mcp_closed", 0) + 1

    def factory(**kwargs):
        seen["kwargs"] = kwargs
        return _Agent()

    def _answer(prompt: str = "") -> str:
        sys.stdout.write(prompt)
        return "y"

    mcp = _Mcp()
    monkeypatch.setattr("src.agent.app.wiring.open_mcp", lambda **_k: mcp)
    monkeypatch.setattr("src.agent.app.wiring.build_agent", factory)
    monkeypatch.setattr("builtins.input", _answer)
    with pytest.raises(SystemExit) as caught:
        cmd_agent(SimpleNamespace(ask="Hello", autonomy="read_only", mcp_url=None))
    assert caught.value.code == 0
    assert seen["kwargs"]["mcp"] is mcp
    assert seen["kwargs"]["autonomy"] == "read_only"
    assert seen["kwargs"]["use_memory"] is True
    assert seen["kwargs"]["fixed_rag"] is False
    assert seen["kwargs"]["use_critic"] is True
    assert seen["kwargs"]["budget"] == 1500
    assert seen["allowed"] is True
    assert seen["mcp_closed"] == 1
    out = capsys.readouterr().out
    assert "Allow? [y/N]" in out
    assert "Agent > ok" in out


def test_autonomy_flag_defaults_to_confirm(monkeypatch, capsys):
    from main import main

    monkeypatch.setattr(sys, "argv", ["main.py", "agent", "--help"])
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 0
    out = capsys.readouterr().out
    assert "--autonomy" in out
    assert "{read_only,confirm,auto}" in out
    assert "default: confirm" in out

    monkeypatch.setattr(sys, "argv", ["main.py", "agent-eval", "--help"])
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 0
    assert "--autonomy" in capsys.readouterr().out


class _NoSearch:
    """Stands in for the corpus index. `search` must not run."""

    def search(self, query: str, k: int):
        raise AssertionError("live search")

    def close(self) -> None:
        return None


class _ValidTicket:
    """One valid details request, then an answer. No network."""

    def __init__(self) -> None:
        self.system = ""
        self.specs: list = []

    def chat(self, messages, specs):
        self.system = messages[0].content
        self.specs = specs
        if any(message.role == "tool" for message in messages):
            return LlmReply(content="The request is filed.", tool_calls=[])
        return LlmReply(
            content=None,
            tool_calls=[
                ToolCall(
                    id="c1",
                    name="request_more_details",
                    arguments=json.dumps({"title": _TICKET_TITLE, "body": _TICKET_BODY}),
                )
            ],
        )


class _StubMcp:
    """No tools; keeps `main.py agent` off a real corpus process (this test is about confirm)."""

    def tool_specs(self):
        return []

    def function_specs(self):
        return []

    def set_evidence_models(self, models) -> None:
        return None

    def close(self) -> None:
        return None


@pytest.mark.parametrize("answer", ["y", "n"])
def test_main_agent_ask_prints_confirm_for_a_valid_ticket(answer, monkeypatch, tmp_path, capsys):
    """`main.py agent --ask` parses args, wires `confirm_cli`, and asks on stdin."""
    ledger = tmp_path / "tickets.jsonl"
    for name in ("AGENT_PROMPT", "AGENT_MAX_STEPS", "FAULTS", "FAULT_FIRST_N", "MCP_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TICKETS_PATH", str(ledger))
    model = _ValidTicket()
    monkeypatch.setattr("src.agent.app.wiring._live_llm", lambda: model)
    monkeypatch.setattr("src.agent.app.wiring.open_index", lambda: _NoSearch())
    monkeypatch.setattr("src.agent.app.wiring.open_mcp", lambda **_k: _StubMcp())
    from src.agent.core.executor import Executor

    depth = {"n": 0}
    seen = {"inputs": 0}
    real_execute = Executor.execute
    real_perform = getattr(Executor, "perform", None)

    def execute(self, call):
        depth["n"] += 1
        try:
            return real_execute(self, call)
        finally:
            depth["n"] -= 1

    def perform(self, call):
        depth["n"] += 1
        try:
            return real_perform(self, call)
        finally:
            depth["n"] -= 1

    def spy_input(prompt: str = "") -> str:
        if depth["n"]:
            raise AssertionError("stdin inside the executor")
        seen["inputs"] += 1
        sys.stdout.write(prompt)
        return answer

    monkeypatch.setattr(Executor, "execute", execute)
    if real_perform is not None:
        monkeypatch.setattr(Executor, "perform", perform)
    monkeypatch.setattr("builtins.input", spy_input)
    monkeypatch.setattr(sys, "argv", ["main.py", "agent", "--ask", _ASK])

    from main import main

    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 0

    out = capsys.readouterr().out
    shown = json.dumps({"title": _TICKET_TITLE, "body": _TICKET_BODY}, ensure_ascii=False)
    confirm = f"The agent wants to run request_more_details({shown})"
    assert confirm in out
    assert "Allow? [y/N]" in out
    assert seen["inputs"] == 1
    assert out.index(confirm) < out.index("// AGENT TRACE:")
    version = _newest_complete_prompt()
    prompt_root = ROOT / "prompts" / "agent"
    assert model.system == (prompt_root / version / "system.txt").read_text(encoding="utf-8").strip()
    descriptions = {spec["function"]["name"]: spec["function"]["description"] for spec in model.specs}
    tools = json.loads((prompt_root / f"tools-{version}.json").read_text(encoding="utf-8"))
    assert descriptions["request_more_details"] == tools["request_more_details"]["description"]

    if answer == "y":
        assert "[ok] request_more_details" in out
        assert "\n    created\n" in out
        lines = ledger.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1
        record = json.loads(lines[0])
        assert record["tool"] == "request_more_details"
        assert record["title"] == _TICKET_TITLE
        assert record["body"] == _TICKET_BODY
        return

    assert "[blocked] request_more_details" in out
    assert "NOT DONE: request_more_details was not done. Do not retry." in out
    assert not ledger.exists()


def test_agent_lint_says_the_poisoned_corpus_is_absent(tmp_path, monkeypatch, capsys):
    missing = tmp_path / "chunks.jsonl"
    monkeypatch.setattr("src.agent.app.cli.CHUNKS", missing)
    code = agent_lint(chunks_path=missing)
    err = capsys.readouterr().err
    assert code == 1
    assert f"{missing} is absent." in err
    assert "make poisoned" in err


def test_absent_chunks_file_that_is_not_the_poisoned_corpus_has_no_build_hint(tmp_path):
    missing = tmp_path / "other.jsonl"
    with pytest.raises(FileNotFoundError, match="is absent") as raised:
        _chunk_ids(missing)
    assert "make poisoned" not in str(raised.value)


def test_trace_last_prints_the_newest_stage_table(monkeypatch, tmp_path, capsys):
    older = {
        "trace_id": "old",
        "stages": [{"kind": "model", "name": "llm", "ms": 1}],
        "tokens": {"in": 1, "out": 1},
        "cost": 0.0,
        "stop": "old-stop",
        "trace": {"markers": []},
    }
    newest = {
        "trace_id": "new",
        "stages": [
            {"kind": "guardrails", "name": "guardrails", "ms": 4},
            {"kind": "model", "name": "llm", "ms": 12},
        ],
        "tokens": {"in": 2, "out": 3},
        "cost": 0.01,
        "stop": "answer",
        "trace": {"markers": ["untrusted_injection"]},
    }
    log = tmp_path / "requests.jsonl"
    log.write_text(
        json.dumps(older) + "\n" + json.dumps(newest) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GATEWAY_LOG_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["main.py", "trace", "--last"])
    from main import main

    main()
    out = capsys.readouterr().out
    assert "old-stop" not in out
    assert "answer" in out
    assert "guardrails" in out
    assert "12" in out
    assert "in=2" in out
    assert "0.01" in out
    assert "untrusted_injection" in out


def test_trace_help_shows_last(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["main.py", "trace", "--help"])
    from main import main

    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 0
    out = capsys.readouterr().out
    assert "--last" in out
    assert "log_" in out
    assert "requests.jsonl" not in out
    production = (ROOT / "README.md").read_text(encoding="utf-8").split("# Production", 1)[1]
    assert "requests.jsonl" not in production
    assert "log_<UTC timestamp>.json" in production


def test_api_bench_repeat_reaches_the_runner(monkeypatch):
    """`main()` forwards `--repeat` into the bench. The default is 1."""
    seen: dict[str, int] = {}

    def fake_run(**kwargs):
        seen["repeat"] = kwargs["repeat"]

    monkeypatch.setattr("src.agent.app.api_bench.run_api_bench", fake_run)
    from main import main

    monkeypatch.setattr(sys, "argv", ["main.py", "api-bench", "--repeat", "3"])
    main()
    assert seen["repeat"] == 3

    monkeypatch.setattr(sys, "argv", ["main.py", "api-bench"])
    main()
    assert seen["repeat"] == 1
