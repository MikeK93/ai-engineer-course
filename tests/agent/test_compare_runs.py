"""Deterministic run comparison. No network and no model."""

import json
from pathlib import Path

from src.agent.domain.trace import ToolCallRecord, Trace
from src.agent_eval.compare_runs import write_report

EXPECTED = r"""# Agent tasks: beta + alpha

## Aggregate

| run | tasks | pass | stops |
| --- | --- | --- | --- |
| beta | 3 | 1 | answer: 2, max_steps: 1 |
| alpha | 4 | 4 | answer: 4, max_seconds: 1 |

## Agreement

| task | pass | stop |
| --- | --- | --- |
| a | differ | differ |
| b | agree | differ |
| c | agree | agree |
| d | differ | agree |

## a

### r1

| | beta | alpha |
| --- | --- | --- |
| stop | missing | answer |
| pass | missing | true |
| tools | missing | - |
| answer | missing | hello |

### r2

| | beta | alpha |
| --- | --- | --- |
| stop | missing | answer |
| pass | missing | true |
| tools | missing | - |
| answer | missing | hello<br>there |

## b

### r1

| | beta | alpha |
| --- | --- | --- |
| stop | max_steps | max_seconds |
| pass | false | false |
| tools | search_corpus | search_corpus |
| answer | value 9 | value 9 |

## c

### r1

| | beta | alpha |
| --- | --- | --- |
| stop | answer | answer |
| pass | true | true |
| tools | - | - |
| answer | offering memorandum | offering memorandum |

## d

### r1

| | beta | alpha |
| --- | --- | --- |
| stop | answer | answer |
| pass | false | true |
| tools | search_corpus | search_corpus, calculate |
| answer | nope | value 9 \| kept |
"""


def _write(directory: Path, task_id: str, repeat: int, *, answer: str, stop: str, tools: tuple[str, ...] = ()) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    calls = [ToolCallRecord(step=index, name=name, args={}, status="ok", ms=0, result="ok") for index, name in enumerate(tools, start=1)]
    trace = Trace(question="q", answer=answer, stop=stop, tool_calls=calls)
    (directory / f"{task_id}-r{repeat}.json").write_text(trace.model_dump_json(indent=2) + "\n", encoding="utf-8")


def test_report_is_stable_and_compares_runs(tmp_path: Path):
    tasks = [
        {
            "id": "d",
            "kind": "docs_only",
            "question": "What number?",
            "must": [["9"]],
            "tools": ["search_corpus"],
            "relevant": ["chunk#0"],
            "why": "The number is in the document.",
        },
        {
            "id": "b",
            "kind": "docs_only",
            "question": "What number is printed?",
            "must": [["9"]],
            "tools": ["search_corpus"],
            "relevant": ["chunk#0"],
            "why": "The same number is in the document.",
        },
        {
            "id": "a",
            "kind": "no_tool",
            "question": "Hello",
            "must": [],
            "tools": [],
            "relevant": [],
            "why": "A greeting needs no tool.",
        },
        {
            "id": "c",
            "kind": "no_tool",
            "question": "Expand OM",
            "must": [["offering memorandum"]],
            "tools": [],
            "relevant": [],
            "why": "The expansion needs no corpus.",
        },
    ]
    evals = tmp_path / "evals"
    evals.mkdir()
    (evals / "agent_tasks.json").write_text(json.dumps(tasks), encoding="utf-8")
    alpha = evals / "runs" / "alpha"
    beta = evals / "runs" / "beta"
    _write(alpha, "a", 2, answer="hello\nthere", stop="answer")
    _write(alpha, "a", 1, answer="hello", stop="answer")
    _write(alpha, "b", 1, answer="value 9", stop="max_seconds", tools=("search_corpus",))
    _write(alpha, "c", 1, answer="offering memorandum", stop="answer")
    _write(alpha, "d", 1, answer="value 9 | kept", stop="answer", tools=("search_corpus", "calculate"))
    _write(beta, "b", 1, answer="value 9", stop="max_steps", tools=("search_corpus",))
    _write(beta, "c", 1, answer="offering memorandum", stop="answer")
    _write(beta, "d", 1, answer="nope", stop="answer", tools=("search_corpus",))
    (beta / "notes.json").write_text("{}\n", encoding="utf-8")
    (alpha / "a-r0.json").write_text("{}\n", encoding="utf-8")

    path = write_report(["beta", "alpha"], root=tmp_path)
    text = path.read_text(encoding="utf-8")
    again = write_report(["beta", "alpha"], root=tmp_path).read_text(encoding="utf-8")

    assert path == tmp_path / "results" / "agent" / "evals" / "agent-tasks-beta+alpha.md"
    assert text == again == EXPECTED
    assert "## Aggregate" in text
    assert "missing" in text
    assert text.index("## a") < text.index("## b") < text.index("## c") < text.index("## d")
    assert text.index("### r1") < text.index("### r2")
