"""Engagement is four counts per owned listing, with no investor identity."""

from fastapi.testclient import TestClient

from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.domain.listing import Listing
from src.agent.domain.sent import Sent
from tests.agent.test_broker_listings import _app, _sign

_SECRET = "inv-secret-id"
_NAME = "Pat Investor"


def _listing(broker_id: str, listing_id: str) -> Listing:
    return Listing(
        id=listing_id,
        broker_id=broker_id,
        address="1 Main St",
        city="Austin",
        source_id="src-1",
    )


def test_one_of_each_returns_four_counts_and_no_investor_identity(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        owner = _sign(app, client, "Broker")
        client.cookies.clear()
        other = _sign(app, client, "Broker")
        app.state.listing_store.save_listing(_listing(owner, "lst-1"))
        app.state.listing_store.save_listing(_listing(other, "lst-2"))
        app.state.watchlist_store.save(_SECRET, "lst-1")
        app.state.watchlist_store.save(_SECRET, "lst-1")
        app.state.watchlist_store.save(_SECRET, "lst-2")
        app.state.session_store.open_listing(_SECRET, "lst-1")
        app.state.session_store.open_listing(_SECRET, "lst-2")
        app.state.sent_store.append(
            Sent(
                listing_id="lst-1",
                tool="request_more_details",
                arguments={"investor_id": _SECRET, "transcript": "hello"},
            )
        )
        app.state.sent_store.append(
            Sent(
                listing_id="lst-1",
                tool="submit_offer",
                arguments={"investor_name": _NAME, "price": 10},
            )
        )
        app.state.sent_store.append(
            Sent(listing_id="lst-2", tool="submit_offer", arguments={"price": 4})
        )
        client.cookies.set(ACCOUNT_COOKIE, seal(owner, app.state.account_secret))
        read = client.get("/desk/engagement")
        assert read.status_code == 200
        assert read.json() == {
            "listings": [
                {
                    "listing_id": "lst-1",
                    "saves": 1,
                    "threads": 1,
                    "requests": 1,
                    "offers": 1,
                }
            ]
        }
        assert _SECRET not in read.text
        assert _NAME not in read.text
        assert "transcript" not in read.text
        client.cookies.set(ACCOUNT_COOKIE, seal(other, app.state.account_secret))
        theirs = client.get("/desk/engagement")
        assert theirs.status_code == 200
        assert theirs.json()["listings"] == [
            {
                "listing_id": "lst-2",
                "saves": 1,
                "threads": 1,
                "requests": 0,
                "offers": 1,
            }
        ]
        assert _SECRET not in theirs.text
