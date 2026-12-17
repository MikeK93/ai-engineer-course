"""One saved listing. Public API: `Watch`.

A row is an investor id and a listing id. It is not a remember-tool fact.
"""

from pydantic import BaseModel, ConfigDict


class Watch(BaseModel):
    """The pair one investor saved. A second save of the same pair is the same row."""

    model_config = ConfigDict(extra="forbid")

    investor_id: str
    listing_id: str
