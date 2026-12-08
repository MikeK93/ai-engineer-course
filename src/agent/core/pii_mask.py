"""PII mask. Public API: `mask_pii`.

Replaces an email, a telephone number, or a Ukrainian ІПН. Other text stays.
Stdlib only: no third-party recognizer.
"""

import re

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# E.164, including +380 with spaces, then a parenthesized or dashed US number.
_PHONE = re.compile(
    r"\+(?:\d[\s.\-]*){7,14}\d"
    r"|\(\d{3}\)[\s.\-]*\d{3}[\s.\-]*\d{4}"
    r"|\b\d{3}[\s.\-]\d{3}[\s.\-]\d{4}\b"
)
_IPN = re.compile(r"\b\d{10}\b")
_IPN_WEIGHTS = (-1, 5, 7, 9, 4, 6, 10, 5, 7)


def mask_pii(text: str) -> str:
    """Return `text` with email, phone, and ІПН replaced."""
    masked = _EMAIL.sub("[EMAIL]", text)
    masked = _PHONE.sub("[PHONE]", masked)
    return _IPN.sub(_ipn, masked)


def _ipn(match: re.Match[str]) -> str:
    digits = match.group(0)
    total = sum(int(digit) * weight for digit, weight in zip(digits, _IPN_WEIGHTS))
    control = total % 11
    if control == 10 or control != int(digits[9]):
        return digits
    return "[IPN]"
