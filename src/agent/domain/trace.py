"""One run, as the scorer and the report read it. Public API: `StepRecord`, `ToolCallRecord`, `Trace`."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class StepRecord(BaseModel):
    """One model or tool call. `kind` is `model` or `tool`. `name` is the model or the tool."""

    model_config = ConfigDict(extra="forbid")

    index: int
    kind: Literal["model", "tool"]
    name: str


class ToolCallRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: int
    name: str
    args: dict[str, Any]
    status: str
    ms: int
    result: str
    attempt: int | None = None


class Trace(BaseModel):
    """`steps` lists each model or tool call, in order. A run may leave it empty.

    `stop` is `answer`, or a limit name such as `max_steps`.
    """

    model_config = ConfigDict(extra="forbid")

    question: str
    answer: str | None
    stop: str
    steps: list[StepRecord] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    usd: float = 0.0
    seconds: float = 0.0
