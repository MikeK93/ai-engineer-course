"""Admin reads every job. Investor and broker lists stay their own."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from src.agent.adapters.job_store import create, update
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.domain.listing import Source
from tests.agent.test_broker_listings import _app, _sign


def test_admin_list_contains_one_listing_batch_and_one_ingest(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        investor = _sign(app, client, "Investor")
        client.cookies.clear()
        broker = _sign(app, client, "Broker")
        client.cookies.clear()
        admin = _sign(app, client, "Admin")
        client.cookies.clear()
        redis = app.state.redis

        async def plant():
            batch = await create(
                redis,
                kind="listing-batch",
                total=1,
                questions=["secret-question-text"],
                started_by=investor,
            )
            ingest = await create(
                redis,
                kind="ingest",
                total=1,
                started_by=broker,
                upload="raw-upload-body",
            )
            return batch["id"], ingest["id"]

        batch_id, ingest_id = client.portal.call(plant)

        async def fail_ingest():
            return await update(
                redis,
                ingest_id,
                status="error",
                error="missing source",
                pending_tool={"name": "submit_offer", "args": {"price": 1}},
            )

        failed = client.portal.call(fail_ingest)
        assert datetime.fromisoformat(failed["created"]).tzinfo is not None
        assert datetime.fromisoformat(failed["finished"]).tzinfo is not None

        client.cookies.set(ACCOUNT_COOKIE, seal(admin, app.state.account_secret))
        listed = client.get("/admin/jobs")
        assert listed.status_code == 200
        rows = {row["id"]: row for row in listed.json()["jobs"]}
        assert rows[batch_id]["kind"] == "listing-batch"
        assert rows[batch_id]["status"] == "pending"
        assert rows[batch_id]["finished"] is None
        assert rows[batch_id]["created"]
        assert rows[ingest_id]["kind"] == "ingest"
        assert rows[ingest_id]["status"] == "error"
        assert rows[ingest_id]["created"] == failed["created"]
        assert rows[ingest_id]["finished"] == failed["finished"]
        assert all(
            set(row) == {"id", "kind", "status", "created", "finished"}
            for row in rows.values()
        )
        assert "secret-question-text" not in listed.text
        assert "raw-upload-body" not in listed.text

        detail = client.get(f"/admin/jobs/{ingest_id}")
        assert detail.status_code == 200
        body = detail.json()
        assert set(body) == {
            "id",
            "kind",
            "status",
            "created",
            "finished",
            "error",
            "result",
            "pending_tool",
        }
        assert body["error"] == "missing source"
        assert body["result"] is None
        assert body["pending_tool"] == {"name": "submit_offer", "args": {"price": 1}}
        assert body["finished"] == failed["finished"]
        assert "secret-question-text" not in detail.text
        assert "raw-upload-body" not in detail.text
        missing = client.get("/admin/jobs/not-a-job")
        assert missing.status_code == 404
        assert missing.json() == {"error": "not found"}

        client.cookies.set(ACCOUNT_COOKIE, seal(investor, app.state.account_secret))
        own = client.get("/jobs")
        assert own.status_code == 200
        assert {row["id"] for row in own.json()["jobs"]} == {batch_id}
        assert client.get("/admin/jobs").status_code == 403
        assert client.get(f"/admin/jobs/{batch_id}").status_code == 403

        client.cookies.set(ACCOUNT_COOKIE, seal(broker, app.state.account_secret))
        uploads = client.get("/desk/jobs")
        assert uploads.status_code == 200
        assert {row["id"] for row in uploads.json()["jobs"]} == {ingest_id}
        assert client.get("/admin/jobs").status_code == 403
        assert client.get(f"/admin/jobs/{ingest_id}").status_code == 403

        client.cookies.clear()
        assert client.get("/admin/jobs").status_code == 403
        assert client.get(f"/admin/jobs/{batch_id}").status_code == 403


def test_admin_opens_the_file_an_ingest_job_stored(tmp_path, monkeypatch):
    uploads = tmp_path / "sources"
    uploads.mkdir()
    monkeypatch.setattr("src.agent.app.job_runner._UPLOADS", uploads)
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        broker = _sign(app, client, "Broker")
        client.cookies.clear()
        admin = _sign(app, client, "Admin")
        client.cookies.clear()
        source = Source(
            id="src-brochure",
            broker_id=broker,
            kind="file",
            locator="brochure.pdf",
            submitted_at=datetime.now(timezone.utc),
        )
        app.state.listing_store.save_source(source)
        (uploads / "src-brochure.pdf").write_bytes(b"%PDF-1.1 brochure")
        redis = app.state.redis

        async def plant():
            return await create(
                redis,
                kind="ingest",
                total=1,
                started_by=broker,
                source_id=source.id,
            )

        job_id = client.portal.call(plant)["id"]
        client.cookies.set(ACCOUNT_COOKIE, seal(admin, app.state.account_secret))
        detail = client.get(f"/admin/jobs/{job_id}")
        assert detail.status_code == 200
        assert detail.json()["source"] == {
            "id": "src-brochure",
            "kind": "file",
            "locator": "brochure.pdf",
            "viewable": True,
        }
        opened = client.get(f"/admin/jobs/{job_id}/source")
        assert opened.status_code == 200
        assert opened.content == b"%PDF-1.1 brochure"
        assert opened.headers["content-type"].startswith("application/pdf")
        assert "inline" in opened.headers["content-disposition"]

        client.cookies.set(ACCOUNT_COOKIE, seal(broker, app.state.account_secret))
        assert client.get(f"/admin/jobs/{job_id}/source").status_code == 403
