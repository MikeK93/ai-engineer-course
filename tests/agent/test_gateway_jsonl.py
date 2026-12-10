"""Gateway JSONL sink and latency percentiles from stored requests."""

import json
import logging

from src.agent.adapters.key_budget import maybe_alert_key_budget
from src.agent.adapters.structured_log import log_request, metrics_snapshot
from src.agent.domain.trace import StepRecord, Trace


def _trace(ms: int, question: str = "hidden-question") -> Trace:
    return Trace(
        question=question,
        answer="2",
        stop="answer",
        steps=[StepRecord(index=1, kind="model", name="llm", ms=ms)],
        tokens_in=2,
        tokens_out=1,
        usd=0.01,
        ttft_ms=ms,
    )


def test_logged_request_and_alert_are_jsonl_lines(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("GATEWAY_LOG_DIR", str(tmp_path))
    trace = _trace(3)
    with caplog.at_level(logging.INFO, logger="agent.request"):
        log_request(trace, trace_id="trace-1", e2e_ms=12.0)
    with caplog.at_level(logging.INFO, logger="agent.alert"):
        maybe_alert_key_budget(spent_usd=8.0, cap_usd=10.0, trace_id="trace-1")
        maybe_alert_key_budget(spent_usd=1.0, cap_usd=10.0, trace_id="quiet")

    request_lines = (tmp_path / "requests.jsonl").read_text(encoding="utf-8").splitlines()
    alert_lines = (tmp_path / "alerts.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(request_lines) == 1
    assert len(alert_lines) == 1

    row = json.loads(request_lines[0])
    assert row["trace_id"] == "trace-1"
    assert row["stop"] == "answer"
    assert row["tokens"] == {"in": 2, "out": 1}
    assert row["cost"] == 0.01
    assert row["stages"] == [{"kind": "model", "name": "llm", "ms": 3}]
    assert row["golden_signals"]["latency"]["e2e_ms"] == 12.0
    assert row["golden_signals"]["latency"]["ttft_ms"] == 3
    assert row["trace"] == trace.model_dump(mode="json")
    assert "hidden-question" not in caplog.records[0].message

    alert = json.loads(alert_lines[0])
    assert alert == {
        "alert": "key_budget_warning",
        "trace_id": "trace-1",
        "spent_usd": 8.0,
        "cap_usd": 10.0,
    }
    assert any(record.name == "agent.alert" for record in caplog.records)


def test_metrics_percentiles_follow_stored_samples(monkeypatch, tmp_path):
    monkeypatch.setenv("GATEWAY_LOG_DIR", str(tmp_path))
    empty = metrics_snapshot()
    assert empty["latency"]["e2e_ms_p50"] is None
    assert empty["latency"]["e2e_ms_p99"] is None
    assert empty["latency"]["ttft_ms_p50"] is None
    assert empty["latency"]["ttft_ms_p99"] is None
    assert "e2e_ms_avg" in empty["latency"]
    assert "ttft_ms_avg" in empty["latency"]

    for ms in (10, 20, 30, 40, 50):
        log_request(_trace(ms), trace_id=f"t-{ms}", e2e_ms=float(ms))
    with (tmp_path / "requests.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("not-json\n")

    latency = metrics_snapshot()["latency"]
    assert latency["e2e_ms_p50"] == 30.0
    assert latency["e2e_ms_p99"] == 50.0
    assert latency["e2e_ms_p50"] <= latency["e2e_ms_p99"]
    assert latency["ttft_ms_p50"] == 30.0
    assert latency["ttft_ms_p99"] == 50.0
    assert latency["ttft_ms_p50"] <= latency["ttft_ms_p99"]
    assert "e2e_ms_avg" in latency
    assert "ttft_ms_avg" in latency
