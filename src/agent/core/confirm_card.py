"""Investor Allow for a stored write. Public API: `allow_answer`.

Calls `Guard.decide` and does not call `perform` or `resume`.
`confirmed_by_server` is why the guard does not ask a second time.
"""

from src.agent.core.guard import Guard

_WRITES = frozenset({"request_more_details", "submit_offer"})


def allow_answer(tool: str, choice: bool) -> bool:
    """False unless the investor chose yes and the guard allows that tool."""
    if not choice or tool not in _WRITES:
        return False
    guard = Guard("confirm", set(_WRITES), confirmed_by_server=set(_WRITES))
    return guard.decide(tool) == "allow"
