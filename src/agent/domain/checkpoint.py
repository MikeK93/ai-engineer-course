"""Serializable loop pause. Public API: `EvidenceSnapshot`, `LoopCheckpoint`."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.agent.domain.trace import StepRecord, ToolCallRecord
from src.agent.domain.types import Message, PendingCall, ToolCall


class EvidenceSnapshot(BaseModel):
    """Plain evidence fields. Core rebuilds the frozen `Evidence` dataclass."""

    model_config = ConfigDict(extra="forbid")

    chunk_ids: list[str] = Field(default_factory=list)
    labels: dict[str, str] = Field(default_factory=dict)
    order: list[str] = Field(default_factory=list)


class LoopCheckpoint(BaseModel):
    """Everything a new `AgentLoop` needs to resume after a confirm pause."""

    model_config = ConfigDict(extra="forbid")

    question: str
    messages: list[Message] = Field(default_factory=list)
    pending_call: PendingCall | None = None
    pending_tool: ToolCall | None = None
    queue: list[ToolCall] = Field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    model_step: int = 0
    unverified: bool = False
    critic_retries: int = 0
    markers: list[str] = Field(default_factory=list)
    evidence: EvidenceSnapshot = Field(default_factory=EvidenceSnapshot)
    steps: list[StepRecord] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    confirm_asked: list[dict[str, Any]] = Field(default_factory=list)
    ttft_ms: int | None = None
