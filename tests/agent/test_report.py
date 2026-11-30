"""Deterministic eval REPORT.md from run artifacts. No network and no model."""

import json
from pathlib import Path

from src.agent.domain.trace import ToolCallRecord, Trace
from src.agent_eval.report import build_markdown, write_report


def _write_trace(
    directory: Path,
    task_id: str,
    *,
    answer: str,
    tools: tuple[tuple[str, str | None], ...] = (),
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    calls = [
        ToolCallRecord(
            step=index,
            name=name,
            args={},
            status="ok",
            ms=1,
            result="ok",
            transport=transport,
        )
        for index, (name, transport) in enumerate(tools, start=1)
    ]
    trace = Trace(question="q", answer=answer, stop="answer", tool_calls=calls, seconds=1.5)
    (directory / f"{task_id}-r1.json").write_text(trace.model_dump_json(indent=2) + "\n", encoding="utf-8")


def test_build_markdown_includes_pass_and_transport(tmp_path: Path):
    tasks = [
        {
            "id": "t1",
            "kind": "docs_only",
            "question": "Price?",
            "must": [["42"]],
            "tools": ["search_corpus"],
            "relevant": ["c#0"],
            "why": "In the doc.",
        },
        {
            "id": "t2",
            "kind": "calc",
            "question": "Divide?",
            "must": [["21"]],
            "tools": ["search_corpus", "calculate"],
            "relevant": ["c#0"],
            "why": "Tool computes.",
        },
    ]
    evals = tmp_path / "evals"
    evals.mkdir()
    (evals / "agent_tasks.json").write_text(json.dumps(tasks), encoding="utf-8")
    run_dir = evals / "runs" / "tiny"
    run_dir.mkdir(parents=True)
    (run_dir / "summary.json").write_text(
        json.dumps(
            {
                "tag": "tiny",
                "command": "python main.py agent-eval --tag tiny",
                "started_utc": "2026-01-01T00:00:00Z",
                "finished_utc": "2026-01-01T00:00:01Z",
                "trace_count": 2,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    _write_trace(run_dir, "t1", answer="price 42", tools=(("search_corpus", "mcp"),))
    _write_trace(
        run_dir,
        "t2",
        answer="21",
        tools=(("search_corpus", "mcp"), ("calculate", "mcp")),
    )

    text = build_markdown("tiny", run_dir, root=tmp_path)

    assert "| pass | 2 |" in text
    assert "| fail | 0 |" in text
    assert "| mcp | 3 |" in text
    assert "all_pure_tool_calls_transport_mcp: True" in text
    assert "| run_dir | evals/runs/tiny |" in text


def test_write_report_writes_run_dir_and_results(tmp_path: Path):
    tasks = [
        {
            "id": "t1",
            "kind": "no_tool",
            "question": "Hi",
            "must": [],
            "tools": [],
            "relevant": [],
            "why": "Greeting.",
        }
    ]
    evals = tmp_path / "evals"
    evals.mkdir()
    (evals / "agent_tasks.json").write_text(json.dumps(tasks), encoding="utf-8")
    run_dir = evals / "runs" / "tiny"
    _write_trace(run_dir, "t1", answer="hello")

    paths = write_report("tiny", root=tmp_path)
    assert paths == [
        tmp_path / "evals" / "runs" / "tiny" / "REPORT.md",
        tmp_path / "results" / "tiny" / "REPORT.md",
    ]
    for path in paths:
        body = path.read_text(encoding="utf-8")
        assert "# Eval report: tiny" in body
        assert "| pass | 1 |" in body
