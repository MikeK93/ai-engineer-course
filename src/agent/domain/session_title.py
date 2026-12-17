"""Sidebar session titles from the first question. Public API: `session_title_from_question`."""

NEW_SESSION_LABEL = "New session"
_TITLE_MAX = 40


def session_title_from_question(question: str | None) -> str:
    if question is None or not question.strip():
        return NEW_SESSION_LABEL
    text = question.strip()
    if len(text) <= _TITLE_MAX:
        return text
    return f"{text[:_TITLE_MAX]}..."