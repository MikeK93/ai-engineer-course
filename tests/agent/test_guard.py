"""Side effects are allowed only by the guard. The guard does not read the answer."""

import pytest

from src.agent.core.guard import Guard


def test_read_only_refuses_a_side_effect():
    guard = Guard("read_only", {"request_more_details"})
    assert guard.decide("request_more_details") == "refuse"
    assert guard.refusal("request_more_details").startswith("NOT DONE:")


def test_auto_allows_a_side_effect():
    guard = Guard("auto", {"request_more_details"})
    assert guard.decide("request_more_details") == "allow"


def test_confirm_must_be_asked():
    guard = Guard("confirm", {"request_more_details"})
    assert guard.decide("request_more_details") == "ask"


def test_confirmed_by_server_allows_under_confirm():
    guard = Guard(
        "confirm",
        {"request_more_details"},
        confirmed_by_server={"request_more_details"},
    )
    assert guard.decide("request_more_details") == "allow"


def test_refusal_text_tells_the_model_not_to_retry():
    assert Guard.refusal("request_more_details") == (
        "NOT DONE: request_more_details was not done. Do not retry."
    )


def test_a_read_is_allowed():
    guard = Guard("read_only", {"request_more_details"})
    assert guard.decide("search_corpus") == "allow"


def test_unknown_autonomy_is_rejected():
    with pytest.raises(ValueError):
        Guard("yes", set())
