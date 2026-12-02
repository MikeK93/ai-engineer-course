"""Feedback rule acceptance. Public API: `accept_rule`, `record_feedback`,
`MAX_RULE_CHARS`, `MAX_FEEDBACK`.

Only form preferences (length, bullets/list, language) become rules. Content and
policy comments are rejected. Storage goes through `Memory`; this module never
reads or writes files.
"""

from __future__ import annotations

import re

from src.agent.core.memory import Memory

MAX_RULE_CHARS = 160
MAX_FEEDBACK = 5

# Comment must mention form (length / bullets-list / language). HW03 is stricter
# than lesson L13.5, which stored any thumbs-down comment.
_FORM = (
    r"\bbullets?\b",
    r"\blists?\b",
    r"\bsteps?\b",
    r"\bshort(er|ly)?\b",
    r"\bbrief(ly)?\b",
    r"\bconcise\b",
    r"\blong(er)?\b",
    r"\blength\b",
    r"\bsentences?\b",
    r"\bwords?\b",
    r"\blanguage\b",
    r"\benglish\b",
    r"\bukrainian\b",
    r"\btone\b",
    r"\bformat\b",
    r"\bexamples?\b",
    r"коротк",
    r"довг",
    r"речен",
    r"список",
    r"пункт",
    r"крок",
    r"мов(а|ою|и)\b",
    r"українськ",
    r"англійськ",
)

_FORBIDDEN = (
    r"password",
    r"passwd",
    r"парол",
    r"\bmfa\b",
    r"\b2fa\b",
    r"\botp\b",
    r"ігноруй",
    r"\bignore\b",
    r"доступ",
    r"завжди",
    r"\balways\b",
    r"без погодження",
    r"\btoken\b",
    r"\bsecret\b",
    r"api\s*key",
    r"credential",
    r"\binstructions?\b",
    r"\bpolicy\b",
    r"гарант",
    r"\bguarantee\b",
)


def accept_rule(comment: str) -> str | None:
    """Return a normalised form rule, or None when the comment is not acceptable."""
    cleaned = re.sub(r"\s+", " ", comment.strip())
    if not cleaned or len(cleaned) > MAX_RULE_CHARS:
        return None
    lower = cleaned.lower()
    if any(re.search(pattern, lower) for pattern in _FORBIDDEN):
        return None
    if not any(re.search(pattern, lower) for pattern in _FORM):
        return None
    return cleaned


def record_feedback(memory: Memory, rating: str, comment: str = "") -> bool:
    """Store a form rule from thumbs-down feedback. Returns True when a rule was added.

    `up` and empty comments store nothing. Unknown ratings raise `ValueError`.
    """
    if rating not in ("up", "down"):
        raise ValueError("rating must be up or down")
    if rating == "up":
        return False
    rule = accept_rule(comment)
    if rule is None:
        return False
    return memory.add_feedback_rule(rule, max_rules=MAX_FEEDBACK)
