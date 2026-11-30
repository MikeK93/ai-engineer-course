"""Access rule. Public API: resolve_doc_types, visible_tools, authorize, needs_confirmation, Denied, DENIED.

Pure: stdlib only, no mcp.
"""

from __future__ import annotations

DENIED = "not available for this account"

_READ_TOOLS = frozenset({"search_corpus", "calculate", "property_metrics"})
_WRITE_TOOLS = frozenset({"request_more_details", "submit_offer"})
_ALL_TOOLS = _READ_TOOLS | _WRITE_TOOLS


class Denied(Exception):
    """The caller may not use that resource. One text for forbidden and unknown."""

    def __init__(self) -> None:
        super().__init__(DENIED)


def resolve_doc_types(requested: str | None, allowed: tuple[str, ...] | None) -> tuple[str, ...] | None:
    """The doc types to search. `None` means every kind. Raises `Denied` outside `allowed`."""
    if requested is None:
        return allowed
    if allowed is not None and requested not in allowed:
        raise Denied
    return (requested,)


def visible_tools(role: str) -> set[str]:
    """Tools a role may see in tools/list."""
    if role == "writer":
        return set(_ALL_TOOLS)
    if role == "reader":
        return set(_READ_TOOLS)
    return set()


def authorize(role: str, tool: str) -> None:
    """Raise `Denied` when the role may not call the tool (same text as unknown)."""
    if tool not in visible_tools(role):
        raise Denied


def needs_confirmation(tool: str) -> bool:
    """True for side-effect tools that must elicit before writing."""
    return tool in _WRITE_TOOLS
