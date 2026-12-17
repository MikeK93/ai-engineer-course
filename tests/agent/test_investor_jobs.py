"""Only an Investor starts listing-batch and shortlist-compare."""

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.job_store import create, get, update
from src.agent.app.api import create_app
from src.agent.domain.types import LlmReply


class _Quiet:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="ok", tokens_in=1, tokens_out=1)


def _env(tmp_path) -> dict[str, str]:
    return {
        "REDIS_URL": "redis://example/0",
        "USER_DB": str(tmp_path / "users.sqlite"),
        "API_KEY_DB": str(tmp_path / "keys.sqlite"),
        "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        "API_ADMIN_TOKEN": "admin-token",
        "ADMIN_USERNAME": "root",
        "ADMIN_PASSWORD": "root-secret",
        "API_KEY_BUDGET_USD": "10",
        "ACCOUNT_COOKIE_SECRET": "cookie-secret",
        "AGENT_PROMPT": "v1",
    }


def test_broker_start_creates_no_job_and_investor_list_shows_the_id(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(environ=_env(tmp_path))

    async def job_ids() -> list[str]:
        found = []
        async for key in redis.scan_iter(match="job:*"):
            found.append(key)
        return found

    with TestClient(app) as client:
        app.state.llm = _Quiet()
        assert client.post("/login", data={"username": "root", "password": "root-secret"}).status_code == 200
        assert client.post(
            "/users",
            json={"username": "bea", "password": "bea-secret", "role": "Broker"},
        ).status_code == 200
        assert client.post(
            "/users",
            json={"username": "ada", "password": "ada-secret", "role": "Investor"},
        ).status_code == 200
        ada = app.state.user_store.by_username("ada")
        assert ada is not None

        client.cookies.clear()
        guest = client.post("/jobs/listing-batch", json={"questions": ["price"]})
        assert guest.status_code == 403
        assert client.portal.call(job_ids) == []
        bearer = client.post(
            "/jobs/listing-batch",
            json={"questions": ["price"]},
            headers={"Authorization": "Bearer admin-token"},
        )
        assert bearer.status_code == 403
        assert client.portal.call(job_ids) == []

        assert client.post("/login", data={"username": "bea", "password": "bea-secret"}).status_code == 200
        assert client.post("/jobs/listing-batch", json={"questions": ["price"]}).status_code == 403
        assert client.post(
            "/jobs/shortlist-compare",
            json={"properties": [{"name": "Alpha", "rent": 1, "area": 1}]},
        ).status_code == 403
        assert client.portal.call(job_ids) == []

        client.cookies.clear()
        assert client.post("/login", data={"username": "ada", "password": "ada-secret"}).status_code == 200
        created = client.post("/jobs/listing-batch", json={"questions": ["price of A"]})
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        stored = client.portal.call(get, redis, job_id)
        assert stored["started_by"] == ada.id
        compared = client.post(
            "/jobs/shortlist-compare",
            json={"properties": [{"name": "Alpha", "rent": 1, "area": 1}]},
        )
        assert compared.status_code == 202
        compare_id = compared.json()["job_id"]

        async def park_ingest() -> str:
            job = await create(
                redis,
                kind="ingest",
                total=1,
                questions=["fetch"],
                started_by=ada.id,
            )
            await update(redis, job["id"], status="needs_confirm", checkpoint={"tool": "x"})
            return job["id"]

        ingest_id = client.portal.call(park_ingest)

        async def park_other_listing() -> str:
            job = await create(
                redis,
                kind="listing-batch",
                total=1,
                questions=["other"],
                started_by="other-account",
            )
            return job["id"]

        other_listing_id = client.portal.call(park_other_listing)
        listed = client.get("/jobs")
        assert listed.status_code == 200
        ids = [item["id"] for item in listed.json()["jobs"]]
        assert job_id in ids
        assert compare_id in ids
        assert ingest_id not in ids
        assert other_listing_id not in ids
        confirmed = client.post(f"/jobs/{ingest_id}/confirm", json={"allow": True})
        assert confirmed.status_code == 404
        parked = client.portal.call(get, redis, ingest_id)
        assert parked["status"] == "needs_confirm"
        assert parked["decision"] is None
