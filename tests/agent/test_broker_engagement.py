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
                arguments={
                    "investor_id": _SECRET,
                    "transcript": "hello",
                    "title": "Roof age",
                },
            )
        )
        app.state.sent_store.append(
            Sent(
                listing_id="lst-1",
                tool="submit_offer",
                arguments={"investor_name": _NAME, "price": 10, "terms": "cash"},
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
        opened = client.get("/desk/listings/lst-1")
        assert opened.status_code == 200
        records = opened.json()["engagement"]
        assert [row["kind"] for row in records] == [
            "save",
            "thread",
            "detail_request",
            "offer",
        ]
        assert records[0] == {"kind": "save"}
        assert records[1]["status"] == "open"
        assert isinstance(records[1]["activity_at"], str) and records[1]["activity_at"]
        assert "pending_tool" not in records[1]
        assert records[2]["title"] == "Roof age"
        assert "investor_id" not in records[2]
        assert "transcript" not in records[2]
        assert records[3]["price"] == 10
        assert records[3]["terms"] == "cash"
        assert "investor_name" not in records[3]
        assert _SECRET not in opened.text
        assert _NAME not in opened.text
        assert "hello" not in opened.text
        assert "transcript" not in opened.text
        app.state.listing_store.save_listing(_listing(owner, "lst-empty"))
        empty = client.get("/desk/listings/lst-empty")
        assert empty.status_code == 200
        assert empty.json()["engagement"] == []
        client.cookies.set(ACCOUNT_COOKIE, seal(other, app.state.account_secret))
        assert client.get("/desk/listings/lst-1").status_code == 404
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
