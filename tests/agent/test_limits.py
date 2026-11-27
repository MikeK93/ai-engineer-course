"""check_limits: a stop reason, or None while the run is inside every cap."""

from pydantic import BaseModel, ConfigDict

from src.agent.core.executor import Executor
from src.agent.core.limits import check_limits
from src.agent.core.loop import AgentLoop
from src.agent.domain.trace import StepRecord, ToolCallRecord, Trace
from src.agent.domain.types import Limits, LlmReply, ToolCall, ToolOutcome


class FrozenClock:
    def __init__(self, now: float) -> None:
        self._now = now

    def now(self) -> float:
        return self._now


def _call(args: dict, name: str = "search_corpus") -> ToolCallRecord:
    return ToolCallRecord(step=1, name=name, args=args, status="ok", ms=1, result="hit")


def _trace(
    *,
    steps: int = 0,
    tokens_in: int = 0,
    tokens_out: int = 0,
    usd: float = 0.0,
    calls: list[ToolCallRecord] | None = None,
) -> Trace:
    return Trace(
        question="q",
        answer=None,
        stop="",
        steps=[StepRecord(index=i + 1, kind="model", name="llm") for i in range(steps)],
        tool_calls=calls or [],
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        usd=usd,
    )


def _limits(**overrides: object) -> Limits:
    values: dict[str, object] = {
        "max_steps": 6,
        "max_tokens": 1000,
        "max_usd": 0.01,
        "max_seconds": 60,
        "max_repeats": 2,
    }
    values.update(overrides)
    return Limits(**values)  # type: ignore[arg-type]


def _inside(trace: Trace, limits: Limits) -> str | None:
    """Part-1 cases sit well inside the request deadline."""
    return check_limits(trace, limits, FrozenClock(1.0), 0.0)


def test_inside_every_limit_does_not_stop():
    reason = _inside(_trace(steps=3, tokens_in=100, tokens_out=20, usd=0.001), _limits())
    assert reason is None


def test_max_steps_trips_at_the_cap():
    limits = _limits(max_steps=6)
    assert _inside(_trace(steps=5), limits) is None
    reason = _inside(_trace(steps=6), limits)
    assert reason is not None
    assert reason.startswith("max_steps")


def test_max_tokens_trips_when_the_total_sits_on_the_cap():
    limits = _limits(max_tokens=1000)
    assert _inside(_trace(tokens_in=900, tokens_out=99), limits) is None
    reason = _inside(_trace(tokens_in=900, tokens_out=100), limits)
    assert reason is not None
    assert reason.startswith("max_tokens")


def test_max_usd_trips_at_the_cap():
    limits = _limits(max_usd=0.01)
    assert _inside(_trace(usd=0.009), limits) is None
    reason = _inside(_trace(usd=0.01), limits)
    assert reason is not None
    assert reason.startswith("max_usd")


def test_deadline_uses_the_clock():
    limits = _limits(max_seconds=60)
    assert check_limits(_trace(), limits, FrozenClock(59.0), 0.0) is None
    reason = check_limits(_trace(), limits, FrozenClock(60.0), 0.0)
    assert reason is not None
    assert reason.startswith("max_seconds")


def test_repeats_ignore_key_order_and_allow_exactly_n():
    limits = _limits(max_repeats=2)
    clock = FrozenClock(1.0)
    pair = [_call({"query": "a", "k": 4}), _call({"k": 4, "query": "a"})]
    assert check_limits(_trace(calls=pair), limits, clock, 0.0) is None
    third = pair + [_call({"query": "a", "k": 4})]
    reason = check_limits(_trace(calls=third), limits, clock, 0.0)
    assert reason is not None
    assert reason.startswith("max_repeats")


def test_distinct_queries_are_not_repeats():
    calls = [_call({"query": query}) for query in "abc"]
    reason = check_limits(_trace(calls=calls), _limits(max_repeats=2), FrozenClock(1.0), 0.0)
    assert reason is None


def test_repeat_blocked_allows_exactly_n_already_run():
    from src.agent.core.limits import repeat_blocked

    one = [_call({"query": "a", "k": 4})]
    pair = one + [_call({"k": 4, "query": "a"})]
    assert repeat_blocked(one, "search_corpus", {"k": 4, "query": "a"}, 2) is False
    assert repeat_blocked(pair, "search_corpus", {"query": "a", "k": 4}, 2) is True
    assert repeat_blocked(pair, "search_corpus", {"query": "b", "k": 4}, 2) is False


class _SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str


class _Hits:
    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        return ToolOutcome(text="html__all-docs#0: rent roll is in the memorandum", status="ok")


class _AlwaysSearch:
    """One search, then a written summary. The step cap must stop before that summary."""

    def __init__(self) -> None:
        self.seen: list[list] = []

    def chat(self, messages: list, specs: list) -> LlmReply:
        self.seen.append(list(messages))
        if len(self.seen) > 1:
            return LlmReply(content="MODEL SUMMARY", tool_calls=[])
        call = ToolCall(
            id="c1",
            name="search_corpus",
            arguments='{"query": "all documents"}',
        )
        return LlmReply(content=None, tool_calls=[call], tokens_in=1, tokens_out=1)


def test_check_all_documents_ends_with_a_partial_answer():
    llm = _AlwaysSearch()
    executor = Executor({"search_corpus": _SearchArgs}, _Hits(), FrozenClock(0.0), deadline=60)
    loop = AgentLoop(
        llm,
        executor,
        [],
        system="SYSTEM",
        clock=FrozenClock(0.0),
        limits=Limits(max_steps=2),
    )
    trace = loop.run("check all documents")
    assert trace.answer
    assert "max_steps" in trace.answer
    assert "html__all-docs#0" in trace.answer
    assert "rent roll" in trace.answer
    assert "MODEL SUMMARY" not in trace.answer
    assert [step.kind for step in trace.steps] == ["model", "tool"]
    assert len(llm.seen) == 1
    assert trace.stop.startswith("max_steps")
