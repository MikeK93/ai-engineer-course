"""Listing-batch job. One bad item does not stop the rest."""

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app
from src.agent.domain.types import LlmReply
from tests.agent.investor_session import attach_investor


class FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        question = messages[-1].content
        if "bad" in question:
            raise RuntimeError("item failed")
        return LlmReply(content=f"ok {question}", tokens_in=1, tokens_out=1)


def test_listing_batch_finishes_when_one_item_fails(monkeypatch, tmp_path):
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
    headers = {"Authorization": "Bearer secret"}

    with TestClient(app) as client:
        app.state.llm = FakeLLM()
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client)
        created = client.post(
            "/jobs/listing-batch",
            json={"questions": ["price of A", "bad listing"]},
            headers=headers,
        )
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        record = {"status": "pending"}
        for _ in range(10):
            record = client.get(f"/jobs/{job_id}", headers=headers).json()
            if record["status"] == "done":
                break
        assert record["status"] == "done"
        assert record["processed"] == 2
        errors = [item for item in record["result"] if "error" in item]
        assert len(errors) == 1
        assert any(item.get("answer") for item in record["result"])
