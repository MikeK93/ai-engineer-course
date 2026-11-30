"""Side-effect policy. Public API: `Guard`.

A tool outside the side-effect set is allowed. `read_only` refuses without asking.
`auto` allows without asking. `confirm` must be asked. This object does not
read the answer and does not call the tool.
"""

from typing import Literal

_AUTONOMY = frozenset({"read_only", "confirm", "auto"})


class Guard:
    """Decide whether one call may run, must be refused, or must be asked."""

    def __init__(self, autonomy: str, side_effects: set[str]) -> None:
        if autonomy not in _AUTONOMY:
            raise ValueError(f"unknown autonomy {autonomy!r}")
        self._autonomy = autonomy
        self._side_effects = set(side_effects)

    def decide(self, name: str) -> Literal["allow", "refuse", "ask"]:
        """`allow` runs the tool. `refuse` does not. `ask` waits for an answer."""
        if name not in self._side_effects or self._autonomy == "auto":
            return "allow"
        if self._autonomy == "read_only":
            return "refuse"
        return "ask"

    @staticmethod
    def refusal(name: str) -> str:
        """Text for a refused or declined call. The model is told not to retry."""
        return f"NOT DONE: {name} was not done. Do not retry."
