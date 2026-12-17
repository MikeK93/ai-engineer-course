"""Shortlist compare uses the listing-batch runner. Progress moves once per property."""

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app
from src.agent.domain.types import LlmReply
from tests.agent.investor_session import attach_investor


class FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def achat(self, messages, specs) -> LlmReply:
        self.calls += 1
        return LlmReply(content="compared", tokens_in=1, tokens_out=1)


def test_shortlist_progress_increments_per_property(monkeypatch, tmp_path):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "USER_DB": str(tmp_path / "users.sqlite"),
        }
    )
    fake = FakeLLM()
    headers = {"Authorization": "Bearer secret"}
    body = {
        "properties": [
            {"name": "Alpha", "rent": 1000, "area": 50},
            {"name": "Beta", "rent": 800, "area": 40},
        ]
    }

    with TestClient(app) as client:
        app.state.llm = fake
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client)
        created = client.post("/jobs/shortlist-compare", json=body, headers=headers)
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        record = client.get(f"/jobs/{job_id}", headers=headers).json()
        assert record["status"] == "done"
        assert record["processed"] == 2
        assert record["kind"] == "shortlist-compare"
        assert fake.calls == 2
