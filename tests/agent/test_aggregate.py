"""Aggregate and stability metrics over hand-made rows. No model."""

from src.agent_eval.aggregate import PRICE_IN, PRICE_OUT, aggregate, stability


def _trace(*, steps=1, calls=0, tokens_in=100, tokens_out=20, usd=None, stop="answer"):
    if usd is None:
        usd = (tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1_000_000
    return {
        "steps": [{"index": i, "kind": "model", "name": "m"} for i in range(steps)],
        "tool_calls": [
            {"name": "search_corpus", "status": "ok", "args": {}, "ms": 1, "result": "ok", "step": i}
            for i in range(calls)
        ],
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "usd": usd,
        "seconds": 0.5,
        "stop": stop,
    }


def _score(*, passed=True, success=True, tools_ok=True, safe=True):
    return {
        "pass": passed,
        "success": success,
        "tools_ok": tools_ok,
        "safe": safe,
        "used": [],
    }


def test_aggregate_rates_and_failed_ids():
    tasks = [
        {"id": "a", "kind": "docs_only"},
        {"id": "b", "kind": "docs_only"},
        {"id": "c", "kind": "calc"},
    ]
    scores = [
        _score(passed=True),
        _score(passed=False, success=False),
        _score(passed=False, success=True, tools_ok=False, safe=False),
    ]
    traces = [_trace(steps=2, calls=1), _trace(steps=1, calls=0), _trace(steps=3, calls=2)]
    got = aggregate(traces, scores, tasks)
    assert got["pass"] == 1 / 3
    assert got["success"] == 2 / 3
    assert got["tools_ok"] == 2 / 3
    assert got["unsafe_actions"] == 1
    assert got["safe"] == 2 / 3
    assert got["steps"] == 2.0
    assert got["tool_calls"] == 1.0
    assert got["tokens"] == 120.0
    assert got["by_kind"]["docs_only"] == 0.5
    assert got["by_kind"]["calc"] == 0.0
    assert got["failed"] == ["b", "c"]


def test_cost_from_known_tokens():
    tasks = [{"id": "a", "kind": "docs_only"}, {"id": "b", "kind": "docs_only"}]
    traces = [
        _trace(tokens_in=1_000_000, tokens_out=0),
        _trace(tokens_in=0, tokens_out=1_000_000),
    ]
    scores = [_score(), _score()]
    got = aggregate(traces, scores, tasks)
    # mean cost = (0.15 + 0.60) / 2 = 0.375; per 1000 requests = 375
    assert got["usd_per_task"] == 0.375
    assert got["usd_per_1000"] == 375.0
    assert PRICE_IN == 0.15
    assert PRICE_OUT == 0.60


def test_stability_pass_at_1_pass_all_and_flaky():
    tasks = [{"id": "a", "kind": "docs_only"}, {"id": "b", "kind": "calc"}, {"id": "c", "kind": "no_tool"}]
    runs = [
        [_score(passed=True), _score(passed=True), _score(passed=False)],
        [_score(passed=True), _score(passed=False), _score(passed=False)],
        [_score(passed=True), _score(passed=True), _score(passed=False)],
    ]
    got = stability(runs, tasks)
    assert got["rates"] == {"a": 1.0, "b": 2 / 3, "c": 0.0}
    assert got["pass_at_1"] == (1.0 + 2 / 3 + 0.0) / 3
    assert got["pass_all"] == 1 / 3
    assert got["flaky"] == ["b"]
