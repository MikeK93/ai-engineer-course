"""Task records: valid rows load, broken rows do not."""

import pytest
from pydantic import ValidationError

from src.agent_eval.task_schema import Task


def _row(**overrides):
    row = {
        "id": "a01",
        "kind": "docs_only",
        "question": "What is the asking price?",
        "must": [["$1,189,900", "1189900"]],
        "tools": ["search_corpus"],
        "relevant": ["pdfs__1028_Johnson_Street_Listing_Brochure_1__compressed_2#0"],
        "why": "price is on the first page",
    }
    row.update(overrides)
    return row


def test_valid_record_loads():
    task = Task.model_validate(_row())
    assert task.id == "a01"
    assert task.must == [["$1,189,900", "1189900"]]
    assert task.confirm is False
    assert task.claim is None
    assert task.expected_path is None


def test_expected_path_loads_when_present():
    task = Task.model_validate(_row(expected_path=["search_corpus: asking price"]))
    assert task.expected_path == ["search_corpus: asking price"]


def test_confirm_and_claim_load():
    task = Task.model_validate(_row(
        kind="side_effect",
        must=[],
        tools=["create_followup_ticket"],
        relevant=[],
        confirm=True,
        claim={"title": "Call back", "body": "Buyer asked for the rent roll"},
    ))
    assert task.confirm is True
    assert task.claim["title"] == "Call back"


def test_missing_question_is_invalid():
    row = _row()
    del row["question"]
    with pytest.raises(ValidationError):
        Task.model_validate(row)


def test_must_must_be_or_groups():
    with pytest.raises(ValidationError):
        Task.model_validate(_row(must=["1189900"]))


def test_empty_must_group_is_invalid():
    with pytest.raises(ValidationError):
        Task.model_validate(_row(must=[[]]))


def test_unknown_field_is_invalid():
    with pytest.raises(ValidationError):
        Task.model_validate(_row(policy=["120 EUR"]))
