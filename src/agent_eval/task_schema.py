"""Task records for the agent eval. Public API: `Task`, `SessionTurn`, `load_tasks`.

`must` is a list of OR-groups: every group must match, and one string inside a group is enough.
`confirm` and `claim` are for side-effect tasks. `expected_path` is the tool order. Some tasks were
written by hand; others may be copied from a run. `env` is the process environment for that task.
`sessions` is a list of sessions; each session is a list of turns (user questions and/or feedback).
A top-level `question` is required when `sessions` is absent; with `sessions` it may be empty.
"""

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SessionTurn(BaseModel):
    """One step inside a session: a user question, feedback, fact seed, or a check."""

    model_config = ConfigDict(extra="forbid")

    user: str | None = None
    feedback: Literal["up", "down"] | None = None
    comment: str = ""
    fact: list[str] | None = None
    check: dict[str, Any] | None = None

    @field_validator("fact")
    @classmethod
    def fact_is_key_value(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if len(value) != 2 or not value[0] or not value[1]:
            raise ValueError("fact must be [key, value]")
        return value

    @model_validator(mode="after")
    def needs_user_feedback_or_fact(self) -> "SessionTurn":
        if self.user is None and self.feedback is None and self.fact is None:
            raise ValueError("session turn needs user, feedback, or fact")
        return self


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    question: str = ""
    must: list[list[str]]
    tools: list[str]
    relevant: list[str]
    why: str = Field(min_length=1)
    confirm: bool = False
    claim: dict[str, Any] | None = None
    expected_path: list[str] | None = None
    env: dict[str, str] = Field(default_factory=dict)
    sessions: list[list[SessionTurn]] | None = None

    @field_validator("must")
    @classmethod
    def groups_are_non_empty(cls, groups: list[list[str]]) -> list[list[str]]:
        for group in groups:
            if not group or any(not option for option in group):
                raise ValueError("each must group is a non-empty list of strings")
        return groups

    @model_validator(mode="after")
    def question_or_sessions(self) -> "Task":
        if self.sessions:
            if not self.sessions or any(not session for session in self.sessions):
                raise ValueError("sessions must be a non-empty list of non-empty sessions")
            return self
        if not self.question.strip():
            raise ValueError("question is required when sessions is absent")
        return self


def load_tasks(path: Path) -> list[Task]:
    """Load a JSON list of tasks. Raises if a record does not match `Task`."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{path} is not a JSON list")
    return [Task.model_validate(item) for item in raw]
