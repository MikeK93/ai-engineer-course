"""Types for one model turn. Public API: `Message`, `ToolCall`, `LlmReply`, `ToolOutcome`, `PendingCall`, `Limits`, `StopReason`.

`ToolCall.arguments` is the raw string from the model. It may be broken JSON.
`StopReason` is `answer`, `confirm` while a side effect waits, or a limit name such as `max_steps`.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

StopReason = str


class ToolCall(BaseModel):
    """One call the model asked for. `arguments` is not parsed here."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    arguments: str


class Message(BaseModel):
    """One chat message. A tool result carries `tool_call_id`. An assistant turn may carry `tool_calls`."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)


class LlmReply(BaseModel):
    """What one model call returned. `content` is empty when the model only asked for tools."""

    model_config = ConfigDict(extra="forbid")

    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0


class ToolOutcome(BaseModel):
    """Text the model can read, plus a status such as `ok` or `error`."""

    model_config = ConfigDict(extra="forbid")

    text: str
    status: str


class PendingCall(BaseModel):
    """A side effect with valid arguments. The tool has not run."""

    model_config = ConfigDict(extra="forbid")

    name: str
    args: dict[str, Any]


class Limits(BaseModel):
    """Caps for one run. Checking them is a later task; this is only the record."""

    model_config = ConfigDict(extra="forbid")

    max_steps: int = 6
    max_tokens: int = 20_000
    max_usd: float = 0.01
    max_seconds: float = 60
    max_call_seconds: float = 15
    max_repeats: int = 2
