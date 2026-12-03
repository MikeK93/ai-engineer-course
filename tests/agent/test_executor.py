"""Executor turns a bad tool call into text. Failures must not raise."""

import json
import threading
import time

from pydantic import BaseModel, ConfigDict

from src.agent.adapters.faults import FaultyTools, ServiceUnavailable, parse_faults
from src.agent.core.diagnostics import diagnostics_tool_results
from src.agent.core.executor import Executor
from src.agent.core.guard import Guard
from src.agent.core.retry import RetryPolicy
from src.agent.domain.trace import ToolCallRecord, Trace
from src.agent.domain.types import PendingCall, ToolCall, ToolOutcome
from src.agent.tools.ticket import TicketArgs


class PriceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price: float


class OkTools:
    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        return ToolOutcome(text="ok", status="ok")


def _executor() -> Executor:
    return Executor({"quote": PriceArgs}, OkTools(), FrozenClock(0.0), deadline=60)


def _call(name: str, arguments: str) -> ToolCall:
    return ToolCall(id="c1", name=name, arguments=arguments)


def test_untrusted_reads_from_optional_name_set():
    plain = _executor()
    assert plain.untrusted("quote") is False
    flagged = Executor(
        {"quote": PriceArgs},
        OkTools(),
        FrozenClock(0.0),
        deadline=60,
        untrusted={"quote"},
    )
    assert flagged.untrusted("quote") is True
    assert flagged.untrusted("missing") is False


def test_unknown_tool_is_an_error_outcome():
    outcome, attempts = _executor().execute(_call("weather", "{}"))
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "weather" in outcome.text
    assert attempts == []


def test_broken_json_is_an_error_outcome():
    outcome, attempts = _executor().execute(_call("quote", '{"price": '))
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "JSON" in outcome.text
    assert attempts == []


def test_validation_error_names_the_field():
    outcome, attempts = _executor().execute(_call("quote", '{"price": "nope"}'))
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "price" in outcome.text
    assert attempts == []


def test_arg_defaults_apply_before_validate_and_reach_the_tool():
    seen: list[dict] = []

    class Rec:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            seen.append(dict(args))
            return ToolOutcome(text="ok", status="ok")

    def defaults(name: str, args: dict) -> dict:
        out = dict(args)
        out.setdefault("price", 12.5)
        return out

    executor = Executor(
        {"quote": PriceArgs},
        Rec(),
        FrozenClock(0.0),
        deadline=60,
        arg_defaults=defaults,
    )
    prepared = executor.prepare(_call("quote", "{}"))
    assert prepared == {"price": 12.5}
    outcome, attempts = executor.execute(_call("quote", "{}"))
    assert outcome.status == "ok"
    assert len(attempts) == 1
    assert seen == [{"price": 12.5}]


class FrozenClock:
    def __init__(self, now: float) -> None:
        self._now = now

    def now(self) -> float:
        return self._now


def test_tool_exception_is_error_text():
    seen: list[tuple[str, dict]] = []

    class Boom:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            seen.append((name, args))
            raise RuntimeError("boom")

    executor = Executor({"quote": PriceArgs}, Boom(), FrozenClock(0.0), deadline=60)
    outcome, _attempts = executor.execute(_call("quote", '{"price": 1}'))
    assert seen == [("quote", {"price": 1.0})]
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "boom" in outcome.text


def test_sleeping_tool_times_out_inside_the_deadline():
    started_tool = threading.Event()

    class Slow:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            started_tool.set()
            time.sleep(2)
            return ToolOutcome(text="late", status="ok")

    executor = Executor({"quote": PriceArgs}, Slow(), FrozenClock(100.0), deadline=100.2)
    started = time.perf_counter()
    outcome, _attempts = executor.execute(_call("quote", '{"price": 1}'))
    elapsed = time.perf_counter() - started
    assert started_tool.is_set()
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "timed out" in outcome.text
    assert elapsed < 1.5


def test_max_call_seconds_caps_each_timeout_attempt():
    """A timeout fault sleeps past the call budget, not the whole request deadline."""
    deadlines: list[float] = []
    slept: list[float] = []

    class Spy(FaultyTools):
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            deadlines.append(deadline)
            return super().call(name, args, deadline)

    tools = Spy(
        OkTools(),
        parse_faults({"FAULTS": "timeout"}),
        FrozenClock(0.0),
        sleep=slept.append,
    )
    executor = Executor(
        {"search_corpus": NoArgs},
        tools,
        FrozenClock(0.0),
        deadline=60,
        max_call_seconds=0.2,
        retry=RetryPolicy({"search_corpus": True}, sleep=lambda _d: None, jitter=lambda: 0.0),
    )
    outcome, attempts = executor.execute(_call("search_corpus", "{}"))
    assert outcome.status == "error"
    assert "unavailable" in outcome.text
    assert len(attempts) == 3
    assert deadlines == [0.2, 0.2, 0.2]
    assert slept == [0.201, 0.201, 0.201]


class Hit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: str
    text: str


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _JsonTools:
    def __init__(self, payload: object) -> None:
        self.payload = payload

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        return ToolOutcome(text=json.dumps(self.payload), status="ok")


def _schema_executor(tools: object) -> Executor:
    executor = Executor(
        {"search_corpus": NoArgs},
        tools,
        FrozenClock(0.0),
        deadline=60,
    )
    executor.execute = diagnostics_tool_results({"search_corpus": Hit})(executor.execute)
    return executor


def test_plain_executor_returns_a_mismatched_result_as_ok():
    """Production execute does not check the tool result."""
    outcome, _attempts = Executor(
        {"search_corpus": NoArgs},
        _JsonTools({"date": "2024-01-01", "text": "Rent is 2."}),
        FrozenClock(0.0),
        deadline=60,
    ).execute(_call("search_corpus", "{}"))
    assert outcome.status == "ok"
    assert json.loads(outcome.text) == {"date": "2024-01-01", "text": "Rent is 2."}


def test_renamed_field_is_schema_error_and_not_none():
    outcome, _attempts = _schema_executor(_JsonTools({"date": "2024-01-01", "text": "Rent is 2."})).execute(
        _call("search_corpus", "{}")
    )
    assert outcome is not None
    assert outcome.status == "schema_error"
    assert outcome.text.startswith("ERROR: unexpected format")
    assert "missing field 'as_of'" in outcome.text
    assert outcome.text.strip() not in {"", "None"}


def test_valid_result_stays_ok():
    outcome, _attempts = _schema_executor(_JsonTools({"as_of": "2024-01-01", "text": "Rent is 2."})).execute(
        _call("search_corpus", "{}")
    )
    assert outcome.status == "ok"
    assert "2024-01-01" in outcome.text


def test_none_result_is_schema_error_and_not_silent():
    class Silent:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            return None

    outcome, _attempts = _schema_executor(Silent()).execute(_call("search_corpus", "{}"))
    assert outcome is not None
    assert outcome.status == "schema_error"
    assert outcome.text.startswith("ERROR: unexpected format")
    assert outcome.text.strip() not in {"", "None"}


class _Counting:
    """Counts calls at the port the executor sees, then forwards."""

    def __init__(self, inner: object | None = None) -> None:
        self.inner = inner
        self.calls = 0

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        if self.inner is None:
            return ToolOutcome(text="ok", status="ok")
        return self.inner.call(name, args, deadline)


def _retry_executor(tools: object, *, safe: bool, clock: FrozenClock | None = None, deadline: float = 60):
    slept: list[float] = []
    timer = clock or FrozenClock(0.0)
    executor = Executor(
        {"search_corpus": NoArgs},
        tools,
        timer,
        deadline,
        retry=RetryPolicy(
            {"search_corpus": safe},
            sleep=slept.append,
            jitter=lambda: 0.2,
        ),
    )
    return executor, slept


def test_fault_first_n_retries_once_then_succeeds():
    port = _Counting(FaultyTools(_Counting(), parse_faults({"FAULTS": "503", "FAULT_FIRST_N": "1"}), FrozenClock(0.0)))
    executor, slept = _retry_executor(port, safe=True)
    outcome, _attempts = executor.execute(_call("search_corpus", "{}"))
    assert port.calls == 2
    assert slept == [0.5]
    assert outcome.status == "ok"
    assert outcome.text == "ok"


def test_always_failing_safe_tool_tries_three_times_and_says_unavailable():
    port = _Counting(FaultyTools(_Counting(), parse_faults({"FAULTS": "503"}), FrozenClock(0.0)))
    executor, slept = _retry_executor(port, safe=True)
    outcome, _attempts = executor.execute(_call("search_corpus", "{}"))
    assert port.calls == 3
    assert slept == [0.5, 1.2]
    assert outcome.status == "error"
    assert outcome.text.startswith("ERROR:")
    assert "unavailable" in outcome.text


def test_429_is_retried_like_503():
    port = _Counting(
        FaultyTools(_Counting(), parse_faults({"FAULTS": "429", "FAULT_FIRST_N": "1"}), FrozenClock(0.0))
    )
    executor, slept = _retry_executor(port, safe=True)
    outcome, _attempts = executor.execute(_call("search_corpus", "{}"))
    assert port.calls == 2
    assert slept == [0.5]
    assert outcome.status == "ok"


def test_three_failures_leave_three_attempt_records():
    port = _Counting(FaultyTools(_Counting(), parse_faults({"FAULTS": "503"}), FrozenClock(0.0)))
    executor, _slept = _retry_executor(port, safe=True)
    outcome, attempts = executor.execute(_call("search_corpus", "{}"))
    trace = Trace(
        question="q",
        answer=outcome.text,
        stop="answer",
        tool_calls=[
            ToolCallRecord(
                step=1,
                name="search_corpus",
                args={},
                status=outcome.status,
                ms=sum(item.ms for item in attempts),
                result=outcome.text,
                attempts=list(attempts),
            )
        ],
    )
    recorded = trace.tool_calls[0].attempts
    assert len(recorded) == 3
    assert [item.attempt for item in recorded] == [1, 2, 3]
    assert [item.error_class for item in recorded] == ["ServiceUnavailable", "ServiceUnavailable", "ServiceUnavailable"]
    assert all(isinstance(item.ms, int) and item.ms >= 0 for item in recorded)


def test_a_recovered_call_records_the_successful_try():
    port = _Counting(
        FaultyTools(_Counting(), parse_faults({"FAULTS": "503", "FAULT_FIRST_N": "1"}), FrozenClock(0.0))
    )
    executor, _slept = _retry_executor(port, safe=True)
    _outcome, attempts = executor.execute(_call("search_corpus", "{}"))
    assert [item.attempt for item in attempts] == [1, 2]
    assert [item.error_class for item in attempts] == ["ServiceUnavailable", None]


def test_side_effect_tool_is_not_retried():
    seen: list[str] = []

    class Offer:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            seen.append(name)
            raise ServiceUnavailable(503)

    slept: list[float] = []
    executor = Executor(
        {"submit_offer": NoArgs},
        Offer(),
        FrozenClock(0.0),
        deadline=60,
        retry=RetryPolicy({"submit_offer": False}, sleep=slept.append, jitter=lambda: 0.2),
    )
    outcome, _attempts = executor.execute(_call("submit_offer", "{}"))
    assert seen == ["submit_offer"]
    assert slept == []
    assert outcome.status == "error"
    assert "unavailable" not in outcome.text


def test_retry_pause_stays_inside_the_deadline():
    port = _Counting(FaultyTools(_Counting(), parse_faults({"FAULTS": "503"}), FrozenClock(0.0)))
    executor, slept = _retry_executor(port, safe=True, deadline=0.4)
    outcome, _attempts = executor.execute(_call("search_corpus", "{}"))
    assert port.calls == 1
    assert slept == []
    assert outcome.status == "error"
    assert "unavailable" in outcome.text


class _SpyGuard(Guard):
    def __init__(self, autonomy: str, names: set[str]) -> None:
        super().__init__(autonomy, names)
        self.seen: list[str] = []

    def decide(self, name: str) -> str:
        self.seen.append(name)
        return super().decide(name)


class _TicketPort:
    def __init__(self) -> None:
        self.calls = 0

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        self.calls += 1
        return ToolOutcome(text="created", status="ok")


def _forbid_stdin(monkeypatch) -> None:
    def _stdin(*_args, **_kwargs):
        raise AssertionError("stdin")

    monkeypatch.setattr("builtins.input", _stdin)


def test_invalid_args_do_not_call_the_guard():
    guard = _SpyGuard("confirm", {"request_more_details"})
    port = _TicketPort()
    executor = Executor(
        {"request_more_details": TicketArgs},
        port,
        FrozenClock(0.0),
        deadline=60,
        guard=guard,
    )
    missing, missing_attempts = executor.execute(_call("request_more_details", '{"title": "Rent roll"}'))
    broken, broken_attempts = executor.execute(_call("request_more_details", '{"title": '))
    assert guard.seen == []
    assert port.calls == 0
    assert missing_attempts == []
    assert broken_attempts == []
    assert not isinstance(missing, PendingCall)
    assert missing.status == "error"
    assert missing.text.startswith("ERROR:")
    assert "body" in missing.text
    assert broken.status == "error"
    assert "JSON" in broken.text


def test_confirm_returns_the_pending_call_and_does_not_run_the_tool(monkeypatch):
    _forbid_stdin(monkeypatch)
    guard = _SpyGuard("confirm", {"request_more_details"})
    port = _TicketPort()
    executor = Executor(
        {"request_more_details": TicketArgs},
        port,
        FrozenClock(0.0),
        deadline=60,
        retry=RetryPolicy({"request_more_details": True}, sleep=lambda _delay: None, jitter=lambda: 0.2),
        guard=guard,
    )
    outcome, attempts = executor.execute(
        _call("request_more_details", '{"title": "Rent roll", "body": "Need it."}')
    )
    assert isinstance(outcome, PendingCall)
    assert outcome.name == "request_more_details"
    assert outcome.args == {"title": "Rent roll", "body": "Need it."}
    assert guard.seen == ["request_more_details"]
    assert port.calls == 0
    assert attempts == []


def test_auto_runs_the_tool(monkeypatch):
    _forbid_stdin(monkeypatch)
    guard = _SpyGuard("auto", {"request_more_details"})
    port = _TicketPort()
    executor = Executor(
        {"request_more_details": TicketArgs},
        port,
        FrozenClock(0.0),
        deadline=60,
        guard=guard,
    )
    outcome, attempts = executor.execute(
        _call("request_more_details", '{"title": "Rent roll", "body": "Need it."}')
    )
    assert not isinstance(outcome, PendingCall)
    assert guard.seen == ["request_more_details"]
    assert port.calls == 1
    assert outcome.status == "ok"
    assert attempts


def test_read_only_refusal_does_not_enter_retry(monkeypatch):
    _forbid_stdin(monkeypatch)
    guard = _SpyGuard("read_only", {"request_more_details"})
    port = _TicketPort()
    executor = Executor(
        {"request_more_details": TicketArgs},
        port,
        FrozenClock(0.0),
        deadline=60,
        retry=RetryPolicy({"request_more_details": True}, sleep=lambda _delay: None, jitter=lambda: 0.2),
        guard=guard,
    )
    outcome, attempts = executor.execute(
        _call("request_more_details", '{"title": "Rent roll", "body": "Need it."}')
    )
    assert not isinstance(outcome, PendingCall)
    assert guard.seen == ["request_more_details"]
    assert port.calls == 0
    assert attempts == []
    assert outcome.status == "blocked"
    assert outcome.text == "NOT DONE: request_more_details was not done. Do not retry."


def test_safe_tool_does_not_retry_a_plain_exception():
    seen: list[int] = []

    class Boom:
        def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
            seen.append(1)
            raise RuntimeError("boom")

    executor, slept = _retry_executor(Boom(), safe=True)
    outcome, _attempts = executor.execute(_call("search_corpus", "{}"))
    assert seen == [1]
    assert slept == []
    assert "boom" in outcome.text
    assert "unavailable" not in outcome.text
