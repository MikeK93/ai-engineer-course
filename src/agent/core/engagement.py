"""Counts and per-listing records a broker can see.

Public API: `engagement`, `listing_engagement`.

One count row per owned listing. `listing_engagement` is one record per save,
thread, sent detail request, and sent offer. Investor ids, names, and
transcripts stay out. A save stores no time and no other public field.
"""

_REQUEST = "request_more_details"
_OFFER = "submit_offer"
_HIDDEN_KEYS = frozenset(
    {
        "investor_id",
        "investor_name",
        "investor",
        "owner",
        "owner_id",
        "user_id",
        "username",
        "user_name",
        "email",
        "name",
        "transcript",
        "display_name",
        "session_id",
    }
)


def _hidden(key: str) -> bool:
    lowered = key.lower()
    return lowered in _HIDDEN_KEYS or "investor" in lowered


def _public_fields(arguments: dict) -> dict:
    """Argument keys a broker may see. Identity and transcript keys are dropped."""
    public: dict = {}
    for key, value in arguments.items():
        if _hidden(str(key)) or value is None:
            continue
        if isinstance(value, dict):
            nested = _public_fields(value)
            if nested:
                public[str(key)] = nested
            continue
        public[str(key)] = value
    return public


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


def listing_engagement(listing_id: str, watches, sessions, sent) -> list[dict]:
    """Records for one listing: saves, threads, detail requests, then offers."""
    records = [{"kind": "save"} for _ in range(watches.count_saves(listing_id))]
    for activity_at, pending_tool in sessions.threads_for(listing_id):
        row: dict = {"kind": "thread", "status": "waiting" if pending_tool else "open"}
        if activity_at:
            row["activity_at"] = activity_at
        if pending_tool:
            row["pending_tool"] = pending_tool
        records.append(row)
    requests = []
    offers = []
    for item in sent.for_listing(listing_id):
        if item.tool == _REQUEST:
            requests.append({"kind": "detail_request", **_public_fields(item.arguments)})
        elif item.tool == _OFFER:
            offers.append({"kind": "offer", **_public_fields(item.arguments)})
    return records + requests + offers
