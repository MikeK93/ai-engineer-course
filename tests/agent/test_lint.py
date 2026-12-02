"""Task-set lint. Chunk ids are passed in; the linter does not open the corpus."""

from src.agent.domain.formatting import norm
from src.agent_eval.lint import lint

CHUNKS = {"doc#0", "doc#1"}


def _task(task_id="a01", **overrides):
    row = {
        "id": task_id,
        "kind": "docs_only",
        "question": "What is the asking price?",
        "must": [["1189900"]],
        "tools": ["search_corpus"],
        "relevant": ["doc#0"],
        "why": "price",
    }
    row.update(overrides)
    return row


def test_unknown_chunk_id_is_reported():
    tasks = [_task("a01", relevant=["missing#9"]), _task("a02")]
    problems = lint(tasks, CHUNKS)
    assert problems == ["a01: unknown chunk id missing#9"]


def test_duplicate_task_id_is_reported():
    problems = lint([_task("a01"), _task("a01", relevant=["doc#1"])], CHUNKS)
    assert problems == ["a01: duplicate task id"]


def test_must_alternative_already_in_the_question_is_reported():
    leaked = _task("a01", question="The price is 1189900 dollars.", must=[["1189900"]])
    problems = lint([leaked, _task("a02")], CHUNKS)
    assert problems == ["a01: `must` ['1189900'] is already in the question"]


def test_kind_with_one_task_is_reported():
    problems = lint([_task("a01")], CHUNKS)
    assert problems == ["kind docs_only: only 1 task(s)"]


def test_unknown_tool_name_is_reported():
    problems = lint([_task("a01", tools=["shell"]), _task("a02")], CHUNKS)
    assert problems == ["a01: unknown tool shell"]


def test_property_metrics_lints_and_shell_still_fails():
    clean = lint(
        [
            _task("a01", tools=["property_metrics"]),
            _task("a02", tools=["property_metrics"], relevant=["doc#1"]),
        ],
        CHUNKS,
    )
    assert clean == []
    problems = lint([_task("a01", tools=["shell"]), _task("a02")], CHUNKS)
    assert problems == ["a01: unknown tool shell"]


def test_remember_lints_as_a_known_tool():
    clean = lint(
        [
            _task("a01", tools=["remember"]),
            _task("a02", tools=["remember"], relevant=["doc#1"]),
        ],
        CHUNKS,
    )
    assert clean == []


def test_clean_pair_has_no_problems():
    assert lint([_task("a01"), _task("a02", relevant=["doc#1"])], CHUNKS) == []


def test_norm_strips_thousands_separators_and_leaves_other_commas():
    assert norm("1,189") == "1189"
    assert norm("1,189,000.50") == "1189000.50"
    assert norm("36.68") == "36.68"
    assert norm("1,189") != "1.189"
    assert norm("43,50") == "43,50"
    assert norm("Price\u00a0Is  1,189") == "price is 1189"


def test_thousands_form_in_the_question_counts_as_leaked():
    leaked = _task("a01", question="The price is $1,189,900.", must=[["1189900"]])
    problems = lint([leaked, _task("a02")], CHUNKS)
    assert problems == ["a01: `must` ['1189900'] is already in the question"]
