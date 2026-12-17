"""The owning broker reads sent rows. Reply and close leave the row in place."""

from fastapi.testclient import TestClient

from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.domain.listing import Listing
from src.agent.domain.sent import Sent
from tests.agent.test_broker_listings import _app, _sign


def _listing(broker_id: str, listing_id: str) -> Listing:
    return Listing(
        id=listing_id,
        broker_id=broker_id,
        address="1 Main St",
        city="Austin",
        source_id="src-1",
    )


def test_reply_and_close_leave_the_sent_row(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        owner = _sign(app, client, "Broker")
        client.cookies.clear()
        other = _sign(app, client, "Broker")
        store = app.state.listing_store
        store.save_listing(_listing(owner, "lst-1"))
        store.save_listing(_listing(other, "lst-2"))
        row = Sent(
            listing_id="lst-1",
            tool="request_more_details",
            arguments={"title": "roof"},
        )
        app.state.sent_store.append(row)
        app.state.sent_store.append(
            Sent(listing_id="lst-2", tool="submit_offer", arguments={"price": 4})
        )
        client.cookies.set(ACCOUNT_COOKIE, seal(owner, app.state.account_secret))
        read = client.get("/desk/listings/lst-1/sent")
        assert read.status_code == 200
        assert read.json() == {
            "sent": [
                {
                    "listing_id": "lst-1",
                    "tool": "request_more_details",
                    "arguments": {"title": "roof"},
                }
            ]
        }
        assert client.post("/listings/lst-1/sent/reply", json={}).status_code == 404
        assert client.post("/listings/lst-1/sent/close", json={}).status_code == 404
        assert client.get("/desk/listings/lst-1/sent").json() == read.json()
        assert app.state.sent_store.for_listing("lst-1") == [row]

        client.cookies.set(ACCOUNT_COOKIE, seal(other, app.state.account_secret))
        refused = client.get("/desk/listings/lst-1/sent")
        assert refused.status_code == 404
        assert "roof" not in refused.text
        assert app.state.sent_store.for_listing("lst-1") == [row]
        theirs = client.get("/desk/listings/lst-2/sent")
        assert theirs.status_code == 200
        assert theirs.json()["sent"][0]["tool"] == "submit_offer"
