"""Side-effect policy. Public API: `Confirm`, `Guard`.

A tool outside the side-effect set is allowed. `read_only` refuses without asking.
`auto` allows without asking. `confirm` asks once.
"""

from collections.abc import Callable, Mapping
from typing import Any

Confirm = Callable[[str, Mapping[str, Any]], bool]

_AUTONOMY = frozenset({"read_only", "confirm", "auto"})


class Guard:
    """Decide whether one call may run. The answer is None, or text starting `NOT DONE:`."""

    def __init__(self, autonomy: str, confirm: Confirm, side_effects: set[str]) -> None:
        if autonomy not in _AUTONOMY:
            raise ValueError(f"unknown autonomy {autonomy!r}")
        self._autonomy = autonomy
        self._confirm = confirm
        self._side_effects = set(side_effects)

    def check(self, name: str, args: Mapping[str, Any]) -> str | None:
        """None when the call may run. Otherwise the model is told it was not done."""
        if name not in self._side_effects:
            return None
        if self._autonomy == "auto":
            return None
        if self._autonomy == "confirm" and self._confirm(name, args):
            return None
        return f"NOT DONE: {name} was not done. Do not retry."
