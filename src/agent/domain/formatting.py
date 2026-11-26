"""Text folding shared by the linter and the scorer. Public API: `norm`."""

import re

# A thousands comma has a digit before it and exactly three digits after it.
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def norm(text: str) -> str:
    """Lower case, collapsed space, thousands commas removed.

    `1,189` becomes `1189`. `1,189,000.50` becomes `1189000.50`.
    `36.68` stays `36.68`. Any other comma stays, so `43,50` does not become `43.50`.
    """
    text = text.lower().replace("\xa0", " ").replace("\u202f", " ")
    text = _THOUSANDS.sub("", text)
    return re.sub(r"\s+", " ", text)
