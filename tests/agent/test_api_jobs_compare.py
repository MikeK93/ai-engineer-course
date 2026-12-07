"""Shortlist compare uses the listing-batch runner. Progress moves once per property."""

import asyncio

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply


class FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def achat(self, messages, specs) -> LlmReply:
        self.calls += 1
        return LlmReply(content="compared", tokens_in=1, tokens_out=1)


def test_shortlist_progress_increments_per_property(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(environ={"REDIS_URL": "redis://example/0", "API_KEY_BUDGET_USD": "10"})
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    headers = {"Authorization": "Bearer secret"}
    body = {
        "properties": [
            {"name": "Alpha", "rent": 1000, "area": 50},
            {"name": "Beta", "rent": 800, "area": 40},
        ]
    }

    with TestClient(app) as client:
        asyncio.run(load_keys(app.state.redis, ["secret"]))
        created = client.post("/v1/jobs/shortlist-compare", json=body, headers=headers)
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        record = client.get(f"/v1/jobs/{job_id}", headers=headers).json()
        assert record["status"] == "done"
        assert record["processed"] == 2
        assert record["kind"] == "shortlist-compare"
        assert fake.calls == 2
