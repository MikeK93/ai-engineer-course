from src.agent.domain.session_title import NEW_SESSION_LABEL, session_title_from_question


def test_empty_question_is_new_session():
    assert session_title_from_question(None) == NEW_SESSION_LABEL
    assert session_title_from_question("   ") == NEW_SESSION_LABEL


def test_short_question_is_trimmed_not_truncated():
    assert session_title_from_question("  Cap rate?  ") == "Cap rate?"


def test_long_question_is_cut_at_forty_with_ellipsis():
    text = "a" * 41
    assert session_title_from_question(text) == ("a" * 40) + "..."
    assert session_title_from_question("a" * 40) == "a" * 40