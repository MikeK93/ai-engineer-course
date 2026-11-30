"""Access rule. Public API: `resolve_doc_types`, `Denied`, `DENIED`. Pure: stdlib only, no mcp."""


DENIED = "not available for this account"


class Denied(Exception):
    """The caller may not use that doc type. One text for forbidden and unknown types."""

    def __init__(self) -> None:
        super().__init__(DENIED)


def resolve_doc_types(requested: str | None, allowed: tuple[str, ...] | None) -> tuple[str, ...] | None:
    """The doc types to search. `None` means every kind. Raises `Denied` outside `allowed`."""
    if requested is None:
        return allowed
    if allowed is not None and requested not in allowed:
        raise Denied
    return (requested,)
