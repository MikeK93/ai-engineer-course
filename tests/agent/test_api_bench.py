"""Offline api-bench: two questions, no live model, artifacts on disk."""

import json

import fakeredis

from src.agent.app.api_bench import QUESTIONS, run_api_bench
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
