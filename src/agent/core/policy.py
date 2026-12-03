"""Shared text policy for memory facts and feedback rules.

Public API: `FORBIDDEN_BASE`, `FORBIDDEN_FEEDBACK_EXTRA`, `FORBIDDEN_FEEDBACK`.
"""

from __future__ import annotations

# Shared reject patterns for facts and feedback (secrets / instruction injection).
FORBIDDEN_BASE = (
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
)

# Feedback-only extras (content/policy comments must not become form rules).
FORBIDDEN_FEEDBACK_EXTRA = (
    r"\bpolicy\b",
    r"гарант",
    r"\bguarantee\b",
)

FORBIDDEN_FEEDBACK = FORBIDDEN_BASE + FORBIDDEN_FEEDBACK_EXTRA
