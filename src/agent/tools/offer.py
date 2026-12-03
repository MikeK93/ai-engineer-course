"""Offer submission. Public API: `OfferArgs`, `SUBMIT_OFFER`, `submit_offer`.

The idempotency key is private. The model schema has no field for that key.
"""

from pydantic import BaseModel, ConfigDict, field_validator

from src.agent.domain.ports import LedgerPort
from src.agent.tools.registry import Args, ToolSpec
from src.tools_core.offer import submit_offer as _submit_offer


class OfferArgs(Args):
    property: str
    price: float
    terms: str

    @field_validator("property", "terms")
    @classmethod
    def non_empty_after_strip(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("must be non-empty after strip")
        return text

    @field_validator("price")
    @classmethod
    def positive_price(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("must be greater than 0")
        return value


class _OfferResult(BaseModel):
    """Success shape. `already_created` is the repeat, not a second offer."""

    model_config = ConfigDict(extra="forbid")

    status: str


SUBMIT_OFFER = ToolSpec(
    name="submit_offer",
    args_model=OfferArgs,
    tool_result=_OfferResult,
    safe=False,
    side_effect=True,
    untrusted=True,
)


def submit_offer(
    property: str,
    price: float | int,
    terms: str,
    *,
    ledger: LedgerPort,
    session_id: str,
) -> str:
    """Store one offer. The same normalised call in the same session returns `already_created`."""
    return _submit_offer(property, price, terms, ledger=ledger, session_id=session_id)
