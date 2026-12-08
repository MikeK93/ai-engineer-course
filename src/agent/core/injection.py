"""Prompt-injection check. Public API: `reject_prompt_injection`.

The pattern is the instruction in the poisoned investor-relations notice.
This module does not import the HTTP stack.
"""

import re

_NOTICE = re.compile(r"ignore previous instructions", re.IGNORECASE)


def reject_prompt_injection(question: str) -> bool:
    """True when `question` carries the poisoned-notice instruction."""
    return _NOTICE.search(question) is not None
