"""One guardrail event. Public API: `GuardrailEvent`.

`time` is when it happened. `listing_id` is empty when the event is not about
one listing. The writer stores the question after the PII mask.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class GuardrailEvent(BaseModel):
    """A retained guardrail outcome. Not a gateway trace line."""

    model_config = ConfigDict(extra="forbid")

    time: datetime
    kind: str
    listing_id: str | None = None
    outcome: str
    question: str
    session_id: str | None = None
