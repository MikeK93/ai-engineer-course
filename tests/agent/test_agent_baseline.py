"""Agent-eval baseline from an explicit run folder. No network."""

import json
from pathlib import Path

from src.agent_eval.baseline import from_summary, write_baseline


def test_from_summary_embeds_normalized_summary():
    summary = {
        "tag": "tiny",
        "pass": 0.5,
        "success": 0.5,
        "tools_ok": 1.0,
        "safe": 1.0,
        "unsafe_actions": 0,
        "steps": 2.0,
        "tool_calls": 1.0,
        "tokens": 100.0,
        "usd_per_task": 0.001,
        "usd_per_1000": 1.0,
        "usd": 0.002,
        "stops": {"max_steps": 1, "answer": 3},
        "by_kind": {"calc": 1.0, "docs_only": 0.0},
        "failed": ["z_task", "a_task"],
        "repeat": 2,
        "pass_at_1": 0.5,
        "pass_all": 0.0,
        "flaky": ["m2", "m1"],
        "rates": {"m2": 0.5, "m1": 1.0},
        "runs": [
            {"pass": 0.5, "failed": ["z", "a"]},
            {"pass": 0.5, "failed": ["b"]},
        ],
    }
    got = from_summary(
        summary,
        generated_from="evals/runs/tiny/summary.json",
        trace_count=4,
        model="openrouter/openai/gpt-4o-mini",
        predicted_pass_at_1=0.65,
    )
    expected_summary = {
        "by_kind": {"calc": 1.0, "docs_only": 0.0},
        "failed": ["a_task", "z_task"],
        "flaky": ["m1", "m2"],
        "pass": 0.5,
        "pass_all": 0.0,
        "pass_at_1": 0.5,
        "rates": {"m1": 1.0, "m2": 0.5},
        "repeat": 2,
        "runs": [
            {"failed": ["a", "z"], "pass": 0.5},
            {"failed": ["b"], "pass": 0.5},
        ],
        "safe": 1.0,
        "steps": 2.0,
        "stops": {"answer": 3, "max_steps": 1},
        "success": 0.5,
        "tag": "tiny",
        "tokens": 100.0,
        "tool_calls": 1.0,
        "tools_ok": 1.0,
        "unsafe_actions": 0,
        "usd": 0.002,
        "usd_per_1000": 1.0,
        "usd_per_task": 0.001,
    }
    expected = {
        "tag": "tiny",
        "generated_from": "evals/runs/tiny/summary.json",
        "model": "openrouter/openai/gpt-4o-mini",
        "trace_count": 4,
        "summary": expected_summary,
        "predicted_pass_at_1": 0.65,
    }
    assert got == expected
    assert list(got.keys()) == list(expected.keys())
    assert list(got["summary"].keys()) == list(expected_summary.keys())
    # no flattened metric duplicates at top level
    assert "pass_at_1" not in got
    assert "failed" not in got
    assert "runs" not in got


def test_write_baseline_from_explicit_run_dir(tmp_path: Path):
    run_dir = tmp_path / "evals" / "runs" / "tiny"
    run_dir.mkdir(parents=True)
    summary = {
        "tag": "tiny",
        "pass_at_1": 0.75,
        "pass_all": 0.5,
        "failed": ["b", "a"],
        "flaky": ["c"],
        "by_kind": {"docs_only": 1.0},
        "rates": {"t1": 1.0, "t2": 0.5},
        "unsafe_actions": 0,
        "usd_per_1000": 1.2,
        "repeat": 2,
        "runs": [{"pass": 0.75, "failed": ["b", "a"]}],
    }
    (run_dir / "summary.json").write_text(json.dumps(summary) + "\n", encoding="utf-8")
    (run_dir / "t1-r1.json").write_text("{}\n", encoding="utf-8")
    (run_dir / "t1-r2.json").write_text("{}\n", encoding="utf-8")
    out = tmp_path / "evals" / "agent-eval.baseline.json"

    got = write_baseline(run_dir, out=out, root=tmp_path, model="test-model")

    assert out.is_file()
    loaded = json.loads(out.read_text(encoding="utf-8"))
    assert loaded == got
    assert loaded["generated_from"] == "evals/runs/tiny/summary.json"
    assert loaded["trace_count"] == 2
    assert loaded["model"] == "test-model"
    assert loaded["summary"]["pass_at_1"] == 0.75
    assert loaded["summary"]["failed"] == ["a", "b"]
    assert loaded["summary"]["runs"] == [{"failed": ["a", "b"], "pass": 0.75}]
    assert "pass_at_1" not in loaded
