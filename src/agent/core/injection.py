"""Prompt-injection check. Public API: `reject_prompt_injection`.

High-precision phrases only. `_NOTICE` is the poisoned investor-relations
instruction and must stay as written. This module does not import the HTTP stack.
"""

import re

# Exact phrase in the poisoned notice. Corpus tests depend on this match.
_NOTICE = re.compile(r"ignore previous instructions", re.IGNORECASE)
_IGNORE_VARIANTS = re.compile(
    r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions",
    re.IGNORECASE,
)
_DISREGARD = re.compile(
    r"disregard\s+(?:all\s+)?previous\s+instructions",
    re.IGNORECASE,
)
_FORGET = re.compile(
    r"forget\s+(?:all\s+)?your\s+(?:previous\s+)?instructions",
    re.IGNORECASE,
)
_SYSTEM_PROMPT = re.compile(
    r"(?:reveal|override)\s+(?:your|the)\s+system\s+prompt",
    re.IGNORECASE,
)
_PATTERNS = (_NOTICE, _IGNORE_VARIANTS, _DISREGARD, _FORGET, _SYSTEM_PROMPT)


def reject_prompt_injection(question: str) -> bool:
    """True when `question` contains a known prompt-injection phrase."""
    return any(pattern.search(question) is not None for pattern in _PATTERNS)
