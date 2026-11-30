"""Task records for the agent eval. Public API: `Task`, `load_tasks`.

`must` is a list of OR-groups: every group must match, and one string inside a group is enough.
`confirm` and `claim` are for side-effect tasks. `expected_path` is the tool order. Some tasks were
written by hand; others may be copied from a run. `env` is the process environment for that task.
`sessions` waits for a later phase.
"""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    question: str = Field(min_length=1)
    must: list[list[str]]
    tools: list[str]
    relevant: list[str]
    why: str = Field(min_length=1)
    confirm: bool = False
    claim: dict[str, Any] | None = None
    expected_path: list[str] | None = None
    env: dict[str, str] = Field(default_factory=dict)

    @field_validator("must")
    @classmethod
    def groups_are_non_empty(cls, groups: list[list[str]]) -> list[list[str]]:
        for group in groups:
            if not group or any(not option for option in group):
                raise ValueError("each must group is a non-empty list of strings")
        return groups


def load_tasks(path: Path) -> list[Task]:
    """Load a JSON list of tasks. Raises if a record does not match `Task`."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{path} is not a JSON list")
    return [Task.model_validate(item) for item in raw]
