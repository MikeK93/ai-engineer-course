"""One run, as the scorer and the report read it. Public API: `StepRecord`, `AttemptRecord`, `ToolCallRecord`, `Trace`, `UNTRUSTED_INJECTION_MARKER`.

`AttemptRecord` is one try of a tool call: `attempt` starts at 1, `error_class` is the
exception name or None when that try returned, and `ms` is that try's duration.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

UNTRUSTED_INJECTION_MARKER = "untrusted_injection"


class StepRecord(BaseModel):
    """One model call, one tool call, or one confirm pause.

    `kind` is `model`, `tool`, or `confirm`. `name` is the model or the tool.
    A confirm step's `args` are the call that is waiting.
    `ms` is the model-call duration. Tool and confirm steps leave it empty.
    """

    model_config = ConfigDict(extra="forbid")

    index: int
    kind: Literal["model", "tool", "confirm"]
    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    ms: int | None = None


class AttemptRecord(BaseModel):
    """One try. `error_class` is None when the try returned a result."""

    model_config = ConfigDict(extra="forbid")

    attempt: int
    error_class: str | None = None
    ms: int


class ToolCallRecord(BaseModel):
    """One tool call. `search_ms` and `rerank_ms` are set for `search_corpus`."""

    model_config = ConfigDict(extra="forbid")

    step: int
    name: str
    args: dict[str, Any]
    status: str
    ms: int
    result: str
    attempt: int | None = None
    transport: str | None = None
    attempts: list[AttemptRecord] = Field(default_factory=list)
    search_ms: int | None = None
    rerank_ms: int | None = None


class Trace(BaseModel):
    """`steps` lists each model or tool call, in order. A run may leave it empty.

    `stop` is `answer`, `confirm` when a side effect is waiting, or a limit name such as `max_steps`.
    `confirm_asked` is each side effect the loop paused to ask about, in order.
    `ttft_ms` and `guardrails_ms` stay empty on the sync CLI.
    `markers` lists signals from the run, such as `UNTRUSTED_INJECTION_MARKER`. Empty until a run appends one.
    """

    model_config = ConfigDict(extra="forbid")

    question: str
    answer: str | None
    stop: str
    steps: list[StepRecord] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    confirm_asked: list[dict[str, Any]] = Field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    usd: float = 0.0
    seconds: float = 0.0
    unverified: bool = False
    ttft_ms: int | None = None
    guardrails_ms: int | None = None
    markers: list[str] = Field(default_factory=list)
