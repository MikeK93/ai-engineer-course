"""PII mask. Public API: `mask_pii`.

Replaces an email, a telephone number, or a Ukrainian ІПН. Other text stays.
Stdlib only: no third-party recognizer.
"""

import re

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# E.164 (+380, +1, EU +44/+49/+33/+48) with spaces, dots, dashes, or parentheses; then US NANP.
# _mask_phone ends on a separator after 11 digits so a following price or year stays.
_PHONE = re.compile(
    r"\+(?:[\s.\-()]*\d){8,15}"
    r"|\(\d{3}\)[\s.\-]*\d{3}[\s.\-]*\d{4}(?!\d)"
    r"|\b\d{3}[\s.\-]\d{3}[\s.\-]\d{4}\b"
)
_IPN = re.compile(r"\b\d{10}\b")
_IPN_WEIGHTS = (-1, 5, 7, 9, 4, 6, 10, 5, 7)


def mask_pii(text: str) -> str:
    """Return `text` with email, phone, and ІПН replaced."""
    masked = _EMAIL.sub("[EMAIL]", text)
    masked = _PHONE.sub(_mask_phone, masked)
    return _IPN.sub(_ipn, masked)


def _mask_phone(match: re.Match[str]) -> str:
    """Mask the phone and put back a following price, id, year, or unit number.

    Once 11 digits are in, the next separated group is not part of the number.
    A parenthesis after 8 digits is a unit number.
    """
    if not match.group(0).startswith("+"):
        return "[PHONE]"
    source = match.string
    seen = 0
    cut = None
    for index in range(match.start(), match.end()):
        char = source[index]
        if char == "(" and seen >= 8:
            cut = index
            while cut > match.start() and source[cut - 1].isspace():
                cut -= 1
            break
        if not char.isdigit():
            continue
        seen += 1
        nxt = source[index + 1] if index + 1 < len(source) else ""
        if nxt.isdigit():
            continue
        cut = index + 1
        if seen >= 11:
            break
    if cut is None or sum(char.isdigit() for char in source[match.start() : cut]) < 8:
        return match.group(0)
    return "[PHONE]" + source[cut : match.end()]


def _ipn(match: re.Match[str]) -> str:
    digits = match.group(0)
    total = sum(int(digit) * weight for digit, weight in zip(digits, _IPN_WEIGHTS))
    control = total % 11
    if control == 10 or control != int(digits[9]):
        return digits
    return "[IPN]"
