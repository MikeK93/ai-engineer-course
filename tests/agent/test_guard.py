"""Side effects are allowed only by the guard. A prompt is not a permission."""

import pytest

from src.agent.core.guard import Guard

_TICKET = {"title": "Rent roll", "body": "Need the trailing twelve months."}


def _asked():
    seen: list[tuple[str, dict]] = []

    def confirm(name: str, args: dict) -> bool:
        seen.append((name, dict(args)))
        return True

    return seen, confirm


def test_read_only_never_calls_confirm():
    seen, confirm = _asked()
    guard = Guard("read_only", confirm, {"request_more_details"})
    text = guard.check("request_more_details", _TICKET)
    assert text is not None
    assert text.startswith("NOT DONE:")
    assert seen == []


def test_auto_never_asks():
    seen, confirm = _asked()
    guard = Guard("auto", confirm, {"request_more_details"})
    assert guard.check("request_more_details", _TICKET) is None
    assert seen == []


def test_confirm_asks_once():
    seen, confirm = _asked()
    guard = Guard("confirm", confirm, {"request_more_details"})
    assert guard.check("request_more_details", _TICKET) is None
    assert seen == [("request_more_details", _TICKET)]


def test_a_declined_side_effect_is_not_done():
    guard = Guard("confirm", lambda name, args: False, {"request_more_details"})
    text = guard.check("request_more_details", _TICKET)
    assert text is not None
    assert text.startswith("NOT DONE:")


def test_a_read_is_allowed_without_asking():
    seen, confirm = _asked()
    guard = Guard("read_only", confirm, {"request_more_details"})
    assert guard.check("search_corpus", {"query": "price"}) is None
    assert seen == []


def test_unknown_autonomy_is_rejected():
    with pytest.raises(ValueError):
        Guard("yes", lambda name, args: True, set())
