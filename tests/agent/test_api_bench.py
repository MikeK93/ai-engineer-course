"""Offline api-bench: two questions, no live model, artifacts on disk."""

import asyncio
import json

import fakeredis
import pytest

from src.agent.app.api_bench import QUESTIONS, format_summary, run_api_bench, summarize
from src.agent.domain.trace import StepRecord, ToolCallRecord, Trace
from src.agent.domain.types import LlmReply


class _FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def achat(self, messages, specs) -> LlmReply:
        self.calls += 1
        return LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)


def test_offline_bench_writes_artifacts(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    runs = tmp_path / "evals" / "runs"
    results = tmp_path / "results"
    llm = _FakeLLM()
    run_api_bench(
        questions=("What is the price?", "What is the rent?"),
        llm=llm,
        tag="api-bench-test",
        runs_dir=runs,
        results_dir=results,
    )
    assert len(QUESTIONS) >= 20
    run_dir = runs / "api-bench-test"
    report = results / "api-bench-test" / "REPORT.md"
    assert run_dir.is_dir()
    assert report.is_file()
    rows = json.loads((run_dir / "rows.json").read_text(encoding="utf-8"))
    assert any(row["cold"] for row in rows)
    assert any(row["pass"] == "on" and row["cached"] for row in rows)
    text = report.read_text(encoding="utf-8")
    assert "Cold start excluded" in text
    cold = next(row for row in rows if row["cold"])
    assert f"| off | {cold['question']} |" not in text
    assert f"| on | {cold['question']} |" in text


class _LoopRedis:
    """Fakeredis that rejects commands after the loop of its first command has closed."""

    def __init__(self, inner) -> None:
        self._inner = inner
        self._loop = None

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if not callable(attr):
            return attr

        def wrapped(*args, **kwargs):
            result = attr(*args, **kwargs)
            if not asyncio.iscoroutine(result):
                return result

            async def run():
                loop = asyncio.get_running_loop()
                if self._loop is None:
                    self._loop = loop
                elif self._loop.is_closed():
                    raise RuntimeError("Event loop is closed")
                return await result

            return run()

        return wrapped


def test_bench_ask_reaches_redis_after_load_keys(tmp_path, monkeypatch):
    inner = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: _LoopRedis(inner),
    )
    run_api_bench(
        questions=("What is the price?",),
        llm=_FakeLLM(),
        tag="api-bench-loop",
        runs_dir=tmp_path / "runs",
        results_dir=tmp_path / "results",
    )
    rows = json.loads((tmp_path / "runs" / "api-bench-loop" / "rows.json").read_text(encoding="utf-8"))
    assert rows[0]["status"] == 200


def _trace(seconds: float, ttft: int, model_ms: int, search_ms: int, rerank_ms: int) -> Trace:
    return Trace(
        question="q",
        answer="a",
        stop="answer",
        seconds=seconds,
        ttft_ms=ttft,
        tokens_in=1000,
        tokens_out=0,
        steps=[StepRecord(index=1, kind="model", name="llm", ms=model_ms)],
        tool_calls=[
            ToolCallRecord(
                step=1,
                name="search_corpus",
                args={},
                status="ok",
                ms=search_ms + rerank_ms,
                result="",
                search_ms=search_ms,
                rerank_ms=rerank_ms,
            )
        ],
    )


def test_fixture_traces_compute_percentiles_and_cost():
    summary = summarize(
        [
            _trace(0.1, 40, 80, 12, 8),
            _trace(0.3, 90, 100, 10, 6),
            _trace(0.5, 120, 200, 14, 10),
        ]
    )
    assert summary["e2e_p50"] == 300
    assert summary["e2e_p99"] == 500
    assert summary["ttft_p50"] == 90
    assert summary["ttft_p99"] == 120
    assert summary["stages"]["model"] == 100
    assert summary["stages"]["search"] == 12
    assert summary["stages"]["rerank"] == 8
    assert summary["cost_per_1000"] == pytest.approx(0.15)
    text = format_summary(summary)
    assert "2026-12-07" in text
    assert "query embeddings $0.0000" in text
    assert "rerank $0.0000" in text
    assert "judge $0.0000" in text


def test_summary_price_date_comes_from_config(monkeypatch):
    monkeypatch.setattr("src.agent.app.config.PRICE_AS_OF", "2030-01-02")
    text = format_summary(summarize([_trace(0.1, 40, 80, 12, 8)]))
    assert "2030-01-02" in text
    assert "2026-12-07" not in text
    assert "model $" in text
    assert "query embeddings $0.0000" in text
    assert "rerank $0.0000" in text
    assert "judge $0.0000" in text


def test_cost_comes_from_reported_usage():
    traces = [_trace(0.1, 40, 80, 12, 8)]
    summary = summarize(traces)
    assert summary["cost_per_1000"] > 0
    assert "usage missing" not in format_summary(summary)


def test_missing_usage_is_explicit_not_zero():
    trace = _trace(0.1, 40, 80, 12, 8).model_copy(update={"tokens_in": 0, "tokens_out": 0})
    summary = summarize([trace])
    assert summary["cost_per_1000"] is None
    text = format_summary(summary)
    assert "usage missing" in text
    assert "Cost per 1000: $0" not in text


def test_bench_report_cost_is_non_zero(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    run_api_bench(
        questions=("What is the price?", "What is the rent?"),
        llm=_FakeLLM(),
        tag="api-bench-cost",
        runs_dir=tmp_path / "runs",
        results_dir=tmp_path / "results",
    )
    text = (tmp_path / "results" / "api-bench-cost" / "REPORT.md").read_text(encoding="utf-8")
    assert "usage missing" not in text
    assert "Cost per 1000: $0.0000" not in text


def test_stage_rows_sum_within_e2e_and_ttft_present():
    summary = summarize([_trace(0.1, 40, 50, 12, 8), _trace(0.3, 90, 100, 10, 6), _trace(0.5, 120, 200, 14, 10)])
    rows = summary["stage_rows"]
    assert [name for name, _ms in rows] == ["search", "rerank", "model", "tool"]
    assert all(ms is not None for _name, ms in rows)
    assert sum(ms for _name, ms in rows) <= summary["e2e_p50"]
    assert summary["ttft_p50"] == 90
    text = format_summary(summary)
    assert "TTFT p50 90 ms" in text
    assert "tool 0" in text


def test_missing_ttft_is_n_a_not_none():
    trace = _trace(0.1, 40, 50, 12, 8).model_copy(update={"ttft_ms": None})
    assert "TTFT n/a" in format_summary(summarize([trace]))
    assert "None" not in format_summary(summarize([trace]))


def test_absent_ttft_search_and_rerank_are_n_a_not_zero():
    """The live bench does not stream, so those rows stay n/a instead of 0."""
    trace = Trace(
        question="q",
        answer="a",
        stop="answer",
        seconds=0.2,
        tokens_in=10,
        tokens_out=1,
        steps=[StepRecord(index=1, kind="model", name="llm", ms=50)],
    )
    text = format_summary(summarize([trace]))
    assert "TTFT n/a" in text
    assert "search n/a" in text
    assert "rerank n/a" in text
    assert "search 0" not in text
    assert "rerank 0" not in text
    assert "TTFT p50 0" not in text
    assert "does not stream" in text


class _StreamLLM(_FakeLLM):
    """Yields one content delta, then the same reply `achat` would return."""

    async def astream(self, messages, specs):
        yield "The"
        yield await self.achat(messages, specs)


def test_stream_ttft_is_first_content_delta_not_the_reply():
    from src.agent.app.api_bench import _Calls

    class _ReplyOnly(_FakeLLM):
        async def astream(self, messages, specs):
            yield await self.achat(messages, specs)

    async def _read(counter):
        async for _item in counter.astream([], []):
            pass

    first = _Calls(_StreamLLM())
    asyncio.run(_read(first))
    assert first.ttft_ms is not None
    reply_only = _Calls(_ReplyOnly())
    asyncio.run(_read(reply_only))
    assert reply_only.ttft_ms is None


def test_repeat_three_shows_cold_row_and_hit_miss_columns(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    questions = ("What is the price?", "What is the rent?")
    run_api_bench(
        questions=questions,
        llm=_FakeLLM(),
        tag="api-bench-repeat",
        runs_dir=tmp_path / "runs",
        results_dir=tmp_path / "results",
        repeat=3,
    )
    rows = json.loads((tmp_path / "runs" / "api-bench-repeat" / "rows.json").read_text(encoding="utf-8"))
    assert len(rows) == 12
    assert sum(1 for row in rows if row["cold"]) == 1
    misses = [row for row in rows if not row["cold"] and not row["cached"]]
    hits = [row for row in rows if row["cached"] and not row["cold"]]
    assert len(misses) == 5
    assert len(hits) == 6
    text = (tmp_path / "results" / "api-bench-repeat" / "REPORT.md").read_text(encoding="utf-8")
    assert "| cold |" in text
    assert "miss p50" in text
    assert "miss p99" in text
    assert "hit p50" in text
    assert "hit p99" in text
    from src.agent.app.api_bench import _percentile

    expected = "| ms | {m50} | {m99} | {h50} | {h99} |".format(
        m50=_percentile([row["ms"] for row in misses], 50),
        m99=_percentile([row["ms"] for row in misses], 99),
        h50=_percentile([row["ms"] for row in hits], 50),
        h99=_percentile([row["ms"] for row in hits], 99),
    )
    assert expected in text


def test_bench_row_records_model_ms(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    run_api_bench(
        questions=("What is the price?",),
        llm=_FakeLLM(),
        tag="api-bench-stage",
        runs_dir=tmp_path / "runs",
        results_dir=tmp_path / "results",
    )
    rows = json.loads((tmp_path / "runs" / "api-bench-stage" / "rows.json").read_text(encoding="utf-8"))
    miss = next(row for row in rows if row["model_calls"])
    assert miss["model_ms"] is not None
