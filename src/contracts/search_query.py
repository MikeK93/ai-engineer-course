"""Public API: `with_property_focus`. Bias a search query toward a property name."""


def with_property_focus(query: str, property: str | None) -> str:
    """Prepend `property` when set and not already present in `query` (case-insensitive)."""
    focus = (property or "").strip()
    if not focus:
        return query
    if focus.casefold() in query.casefold():
        return query
    return f"{focus} {query}".strip()
