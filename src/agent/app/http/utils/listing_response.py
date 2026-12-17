"""JSON shapes for desk and admin listing rows."""


def listing_json(store, listing) -> dict:
    """Listing fields plus the source filename or link locator for document links."""
    body = listing.model_dump(mode="json")
    source = store.source(listing.source_id)
    locator = source.locator.strip() if source is not None else ""
    body["source_locator"] = locator or None
    return body