"""System text that pins a listing thread to one card. Public API: `listing_context`."""

from src.agent.domain.listing import Listing


def listing_context(listing: Listing) -> str:
    """Fields the model may use for this thread. An empty field stays empty."""
    rows = [
        ("Address", _text(listing.address)),
        ("City", _text(listing.city)),
        ("Price", _number(listing.price)),
        ("NOI", _number(listing.noi)),
        ("Cap rate", _number(listing.cap_rate)),
        ("Size", _number(listing.size)),
        ("As of", _text(listing.as_of)),
        ("Name", _text(listing.name)),
        ("Deal type", _text(listing.deal_type)),
        ("Property type", _text(listing.property_type)),
        ("Type detail", _text(listing.type_other)),
        ("Total price", _number(listing.total_price)),
        ("Lot size", _number(listing.size_sqft)),
        ("Condition", _text(listing.condition)),
        ("Region", _text(listing.region)),
        ("Postal code", _text(listing.postal_code)),
        ("Amenities", _text(listing.amenities)),
        ("Seller", _text(listing.seller)),
    ]
    lines = [
        "This conversation is about one listing. These fields are that listing.",
        "Answer questions about it from these fields.",
        "An empty field is unknown. Do not fill it from a search or a guess.",
    ]
    lines.extend(f"{label}: {value}" for label, value in rows)
    return "\n".join(lines)


def _text(value: str | None) -> str:
    if value is None or not value.strip():
        return "empty"
    return value.strip()


def _number(value: float | None) -> str:
    if value is None:
        return "empty"
    return str(value)
