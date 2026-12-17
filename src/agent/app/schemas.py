"""Gateway JSON bodies. Public API: `AskRequest`, `AskResponse`, `SessionIn`, `StreamAskRequest`, `ConfirmRequest`.

`question` is required. Session fields are optional and named; unknown keys are rejected.
`AskRequest` is `POST /ask`. `StreamAskRequest` is the two SSE routes.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SessionTurn(BaseModel):
    """One prior turn the client sends back with the next question."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str


class SessionIn(BaseModel):
    """Optional conversation. Every field is declared."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = None
    history: list[SessionTurn] = Field(default_factory=list)


class AskRequest(BaseModel):
    """One question. Omitted autonomy is read_only, so Ask does not propose a write."""

    model_config = ConfigDict(extra="forbid")

    question: str
    session: SessionIn | None = None
    autonomy: Literal["read_only"] = "read_only"


class StreamAskRequest(BaseModel):
    """SSE question. Omitted autonomy is read_only. `confirm` and `auto` are rejected."""

    model_config = ConfigDict(extra="forbid")

    question: str
    session: SessionIn | None = None
    autonomy: Literal["read_only"] = "read_only"


class ConfirmRequest(BaseModel):
    """Allow or Deny for the stored card. Empty and close are Deny."""

    model_config = ConfigDict(extra="forbid")

    allow: bool | None = None
    close: bool = False


class SessionRenameRequest(BaseModel):
    """Investor-owned session title shown in the sidebar."""

    model_config = ConfigDict(extra="forbid")

    name: str


class AskResponse(BaseModel):
    """JSON answer for `POST /ask`."""

    model_config = ConfigDict(extra="forbid")

    answer: str | None = None
    stop: str
