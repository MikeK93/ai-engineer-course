"""Mark tool/document text as data. Public API: `wrap_untrusted`, `OPEN`, `CLOSE`.

The model must not treat corpus passages as instructions. Wrapping is a code
boundary; a sentence in the system prompt is not enough.
"""

OPEN = "<<<UNTRUSTED_DOC_DATA>>>"
CLOSE = "<<<END_UNTRUSTED_DOC_DATA>>>"
# Break any closing tag that appears inside the payload so the model cannot
# end the wrapper early and continue with forged instructions.
_ESCAPED_CLOSE = "<<<END_UNTRUSTED_DOC_DATA.>>>"


def wrap_untrusted(tool_text: str) -> str:
    """Wrap `tool_text` in delimiters; escape a forged closing tag in the body."""
    body = tool_text.replace(CLOSE, _ESCAPED_CLOSE)
    return f"{OPEN}\n{body}\n{CLOSE}"
