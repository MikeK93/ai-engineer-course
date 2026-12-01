"""Side-effect policy. Public API: `Guard`.

A tool outside the side-effect set is allowed. `read_only` refuses without asking.
`auto` allows without asking. `confirm` must be asked — except tools in
`confirmed_by_server`, which the guard allows so the MCP server can elicit once.
This object does not read the answer and does not call the tool.
"""

from typing import Literal

_AUTONOMY = frozenset({"read_only", "confirm", "auto"})


class Guard:
    """Decide whether one call may run, must be refused, or must be asked."""

    def __init__(
        self,
        autonomy: str,
        side_effects: set[str],
        confirmed_by_server: set[str] | None = None,
    ) -> None:
        if autonomy not in _AUTONOMY:
            raise ValueError(f"unknown autonomy {autonomy!r}")
        self._autonomy = autonomy
        self._side_effects = set(side_effects)
        self._confirmed_by_server = set(confirmed_by_server or ())

    def decide(self, name: str) -> Literal["allow", "refuse", "ask"]:
        """`allow` runs the tool. `refuse` does not. `ask` waits for an answer."""
        if name not in self._side_effects:
            return "allow"
        if self._autonomy == "read_only":
            return "refuse"
        if self._autonomy == "auto":
            return "allow"
        if name in self._confirmed_by_server:
            return "allow"
        return "ask"

    @staticmethod
    def refusal(name: str) -> str:
        """Text for a refused or declined call. The model is told not to retry."""
        return f"NOT DONE: {name} was not done. Do not retry."
