"""Citation critic (P6.11)."""

from src.agent.core.critic import critic, extract_citations, load_critic_messages
from src.agent.domain.evidence import Evidence


def _evidence(*ids: str, labels: dict[str, str] | None = None) -> Evidence:
    ordered = tuple(ids)
    return Evidence(
        chunk_ids=frozenset(ordered),
        labels=dict(labels or {}),
        order=ordered,
    )


def test_correct_chunk_id_citation_passes():
    assert (
        critic(
            "Asking price is $1 [html__20-ohltown-rd-austintown-sale#0].",
            _evidence("html__20-ohltown-rd-austintown-sale#0"),
        )
        is None
    )


def test_unknown_chunk_id_is_flagged():
    msg = critic(
        "Use charger C1 [pdfs__wrong-doc#0].",
        _evidence(
            "pdfs__OAM-European-Value-Fund-Offering-Memorandum-2020-12-31---Addendum-2021-12-23@addendum-1#3"
        ),
    )
    assert msg is not None
    assert "pdfs__wrong-doc#0" in msg


def test_searched_but_uncited_is_flagged():
    msg = critic("The notice is 60 days.", _evidence("html__redemption-notice-2026#0"))
    assert msg is not None
    assert "cite" in msg.lower() or "citation" in msg.lower()


def test_no_search_without_citation_is_fine():
    assert critic("Hello! How can I help?", Evidence()) is None


def test_s_label_resolves_through_labels_map():
    labels = {"S1": "html__doc#0"}
    assert critic("Rent is 2 [S1].", _evidence("html__doc#0", labels=labels)) is None
    bad = critic("Rent is 2 [S2].", _evidence("html__doc#0", labels=labels))
    assert bad is not None


def test_wrapped_chunk_id_counts_as_the_bare_id():
    cid = "pdfs__1028_Johnson_Street_Listing_Brochure_1__compressed_2#abc"
    answer = f"The price is $1 (source: [chunk id: {cid}])."
    assert extract_citations(answer) == [cid]
    assert critic(answer, _evidence(cid)) is None


def test_wrapped_unknown_chunk_id_is_reported_bare():
    msg = critic("See [chunk id: pdfs__wrong#0].", _evidence("pdfs__doc#0"))
    assert msg is not None
    assert "pdfs__wrong#0" in msg


def test_extract_citations_handles_at_and_hash():
    ids = extract_citations(
        "See [pdfs__OAM-European-Value-Fund-Offering-Memorandum-2020-12-31---Addendum-2021-12-23@addendum-1#3]."
    )
    assert ids == [
        "pdfs__OAM-European-Value-Fund-Offering-Memorandum-2020-12-31---Addendum-2021-12-23@addendum-1#3"
    ]


def test_retry_wording_comes_from_versioned_prompt_files():
    messages = load_critic_messages("v1")
    assert "{cid}" in messages.unknown
    assert "chunk id" in messages.missing.lower()
    got = critic("x [html__missing#0].", _evidence("html__doc#0"), messages=messages)
    assert got == messages.unknown.format(cid="html__missing#0")
