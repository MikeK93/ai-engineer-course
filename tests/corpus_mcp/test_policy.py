"""Access rule table: which doc types a call may search. Pure; no mcp import."""

import pytest

from src.corpus_mcp.policy import Denied, resolve_doc_types


@pytest.mark.parametrize(
    ("requested", "allowed", "expected"),
    [
        (None, None, None),
        (None, ("listing", "other"), ("listing", "other")),
        ("listing", None, ("listing",)),
        ("listing", ("listing",), ("listing",)),
        ("listing", ("listing", "other"), ("listing",)),
    ],
)
def test_allowed_requests_resolve(requested, allowed, expected):
    assert resolve_doc_types(requested, allowed) == expected


@pytest.mark.parametrize("requested", ["fund_om", "nonexistent", ""])
def test_a_type_outside_the_allow_list_is_denied(requested):
    with pytest.raises(Denied):
        resolve_doc_types(requested, ("listing",))


def test_denied_text_is_the_same_for_forbidden_and_unknown():
    messages = set()
    for requested in ("fund_om", "nonexistent"):
        with pytest.raises(Denied) as err:
            resolve_doc_types(requested, ("listing",))
        messages.add(str(err.value))
    assert len(messages) == 1
