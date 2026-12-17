"""Counts a broker can see. Public API: `engagement`.

One row per owned listing: watchlist saves, threads opened, sent requests,
and sent offers. Investor ids, names, and transcripts stay out.
"""

_REQUEST = "request_more_details"
_OFFER = "submit_offer"


def engagement(broker_id: str, listings, watches, sessions, sent) -> list[dict]:
    """Four numbers for each listing this broker owns."""
    rows = []
    for listing in listings.for_broker(broker_id):
        sent_rows = sent.for_listing(listing.id)
        rows.append(
            {
                "listing_id": listing.id,
                "saves": watches.count_saves(listing.id),
                "threads": sessions.count_for_listing(listing.id),
                "requests": sum(row.tool == _REQUEST for row in sent_rows),
                "offers": sum(row.tool == _OFFER for row in sent_rows),
            }
        )
    return rows
