"""One listing and its source document. Public API: `Listing`, `Source`.

The catalog is not a type. It is the published rows of a `ListingStore`.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Source(BaseModel):
    """A file or one-time link snapshot one broker submitted. `body` is the retained text."""

    model_config = ConfigDict(extra="forbid")

    id: str
    broker_id: str
    kind: Literal["file", "link"]
    locator: str
    body: str = ""
    submitted_at: datetime


class Listing(BaseModel):
    """A property owned by one broker. Card fields sit beside the extracted schema fields."""

    model_config = ConfigDict(extra="forbid")

    id: str
    broker_id: str
    address: str
    city: str
    price: float | None = None
    noi: float | None = None
    cap_rate: float | None = None
    size: float | None = None
    as_of: str | None = None
    source_id: str
    published: bool = False
    name: str | None = None
    deal_type: str | None = None
    property_type: str | None = None
    type_other: str | None = None
    total_price: float | None = None
    size_sqft: float | None = None
    condition: str | None = None
    region: str | None = None
    postal_code: str | None = None
    amenities: str | None = None
    seller: str | None = None
