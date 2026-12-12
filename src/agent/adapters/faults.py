"""Fault plan and a ToolPort that injects it. Public API: `FaultEntry`, `FaultPlan`, `parse_faults`, `FaultyTools`, `ServiceUnavailable`.

`FAULTS` is a comma-separated list. Each item is a fault name, or `tool:fault`.
Names are `timeout`, `503`, `429`, `schema`, and `dupe`.
`FAULT_FIRST_N` is how many matching calls fail. Leave it unset and every matching call fails.
A tool-specific item wins over a bare name. Several bare names stay in order; the first one applies.
`FaultyTools` is a ToolPort. Timeout sleeps past the deadline. 503 and 429 raise `ServiceUnavailable`.
`schema` renames `as_of` to `date` in a JSON result.
`dupe` calls the inner tool, drops that result, and calls it again. The second
call still goes through the tool, so a ticket's idempotency key still applies.
"""

import asyncio
import json
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from src.agent.domain.ports import Clock, ToolPort
from src.agent.domain.types import ToolOutcome

_NAMES = frozenset({"timeout", "503", "429", "schema", "dupe"})


@dataclass(frozen=True)
class FaultEntry:
    """One fault. `tool` is None when the fault applies to every tool."""

    tool: str | None
    fault: str


@dataclass(frozen=True)
class FaultPlan:
    """The parsed `FAULTS` list and `FAULT_FIRST_N`."""

    entries: tuple[FaultEntry, ...]
    first_n: int | None

    def fault_for(self, tool: str) -> str | None:
        """The fault for this tool, or None when this call is not faulted."""
        for entry in self.entries:
            if entry.tool == tool:
                return entry.fault
        for entry in self.entries:
            if entry.tool is None:
                return entry.fault
        return None


def parse_faults(environ: Mapping[str, str] | None = None) -> FaultPlan:
    """Read `FAULTS` and `FAULT_FIRST_N`. An unknown fault name raises ValueError."""
    env = os.environ if environ is None else environ
    entries = tuple(_entry(part) for part in _parts(env.get("FAULTS", "")))
    return FaultPlan(entries, _first_n(env.get("FAULT_FIRST_N", "")))


def _parts(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _entry(token: str) -> FaultEntry:
    if ":" in token:
        tool, fault = token.split(":", 1)
        tool, fault = tool.strip(), fault.strip()
        if not tool or not fault:
            raise ValueError(f"expected tool:fault, got {token!r}")
    else:
        tool, fault = None, token.strip()
    if fault not in _NAMES:
        raise ValueError(f"unknown fault {fault!r}")
    return FaultEntry(tool, fault)


def _first_n(raw: str) -> int | None:
    text = raw.strip()
    if not text:
        return None
    if not text.isdigit():
        raise ValueError(f"FAULT_FIRST_N must be a non-negative integer, got {raw!r}")
    return int(text)


class ServiceUnavailable(Exception):
    """The tool answered 503 or 429. `code` is that status."""

    def __init__(self, code: int) -> None:
        self.code = code
        super().__init__(str(code))


class FaultyTools:
    """ToolPort wrapper. The first `FAULT_FIRST_N` matching calls fail; later calls use the inner port."""

    def __init__(
        self,
        inner: ToolPort,
        plan: FaultPlan,
        clock: Clock,
        *,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._inner = inner
        self._plan = plan
        self._clock = clock
        self._sleep = sleep or time.sleep
        self._fired = 0

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        """Inject the plan's fault, or forward the call once the budget is spent."""
        fault = self._plan.fault_for(name)
        if fault is None or not self._budget_open():
            return self._inner.call(name, args, deadline)
        self._fired += 1
        if fault == "timeout":
            remaining = deadline - self._clock.now()
            self._sleep(max(remaining, 0.0) + 0.001)
            raise TimeoutError("timed out")
        if fault in ("503", "429"):
            raise ServiceUnavailable(int(fault))
        if fault == "schema":
            return _rename_as_of(self._inner.call(name, args, deadline))
        if fault == "dupe":
            self._inner.call(name, args, deadline)
            return self._inner.call(name, args, deadline)
        raise ValueError(f"fault {fault!r} is not injected here")

    async def acall(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        """Async `call`. A timeout fault awaits `asyncio.sleep`, then later calls delegate."""
        fault = self._plan.fault_for(name)
        if fault is None or not self._budget_open():
            return await self._inner.acall(name, args, deadline)
        self._fired += 1
        if fault == "timeout":
            remaining = deadline - self._clock.now()
            await asyncio.sleep(max(remaining, 0.0) + 0.001)
            raise TimeoutError("timed out")
        if fault in ("503", "429"):
            raise ServiceUnavailable(int(fault))
        if fault == "schema":
            return _rename_as_of(await self._inner.acall(name, args, deadline))
        if fault == "dupe":
            await self._inner.acall(name, args, deadline)
            return await self._inner.acall(name, args, deadline)
        raise ValueError(f"fault {fault!r} is not injected here")

    def _budget_open(self) -> bool:
        if self._plan.first_n is None:
            return True
        return self._fired < self._plan.first_n


def _rename_as_of(outcome: ToolOutcome) -> ToolOutcome:
    """Replace the `as_of` field with `date`. An error result is left unchanged."""
    if outcome.status != "ok":
        return outcome
    try:
        payload = json.loads(outcome.text)
    except json.JSONDecodeError:
        return outcome
    renamed = _rename_key(payload)
    if renamed == payload:
        return outcome
    return ToolOutcome(text=json.dumps(renamed), status=outcome.status)


def _rename_key(node: object) -> object:
    if isinstance(node, dict):
        return {"date" if key == "as_of" else key: _rename_key(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_rename_key(item) for item in node]
    return node
