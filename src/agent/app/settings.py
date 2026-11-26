"""Whether a run stores its step list. Public API: `Settings`, `load_settings`, `steps_to_store`.

The domain trace always has `steps`. This module decides if a run fills that list.
It is the only place that reads `AGENT_RECORD_STEPS`. Domain code does not.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass

from src.agent.domain.trace import StepRecord

_OFF = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Settings:
    """`record_steps` is on unless the environment turns it off."""

    record_steps: bool = True


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    """Read `AGENT_RECORD_STEPS`. Missing or blank stays on. `0`, `false`, `no`, and `off` turn it off."""
    env = os.environ if environ is None else environ
    raw = env.get("AGENT_RECORD_STEPS")
    if raw is None or not raw.strip():
        return Settings()
    return Settings(record_steps=raw.strip().lower() not in _OFF)


def steps_to_store(steps: list[StepRecord], settings: Settings) -> list[StepRecord]:
    """The step list a run puts on the trace. Off stores nothing."""
    return list(steps) if settings.record_steps else []
