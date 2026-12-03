"""Search arg defaults from memory. Public API: `with_search_defaults`, `bind_search_defaults`.

Fills optional `property` from profile `focus_property` when the model omitted it.
Explicit `property` wins. The tool name set lives at the composition root.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from typing import Any

ArgDefaults = Callable[[str, dict[str, Any]], dict[str, Any]]
ArgDefaultsBinder = Callable[[Mapping[str, str]], ArgDefaults | None]


def with_search_defaults(args: Mapping[str, Any], profile: Mapping[str, str]) -> dict[str, Any]:
    """Fill `property` from `focus_property` when omitted. Explicit wins."""
    out = dict(args)
    if out.get("property"):
        return out
    focus = profile.get("focus_property")
    if focus:
        out["property"] = focus
    return out


def bind_search_defaults(tool_names: Collection[str]) -> ArgDefaultsBinder:
    """Build a profile → ArgDefaults binder for the named search tools (app wires the names)."""
    names = frozenset(tool_names)

    def binder(profile: Mapping[str, str]) -> ArgDefaults | None:
        if not profile.get("focus_property"):
            return None

        def defaults(name: str, args: dict[str, Any]) -> dict[str, Any]:
            if name not in names:
                return args
            return with_search_defaults(args, profile)

        return defaults

    return binder
