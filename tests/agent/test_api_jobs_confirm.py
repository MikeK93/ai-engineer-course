"""A side-effect pause waits. Confirm enqueues resume; poll GET until done."""

import json

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app
from src.agent.domain.types import LlmReply, ToolCall
from tests.agent.investor_session import attach_investor


class ConfirmLLM:
    def __init__(self, call: ToolCall) -> None:
        self.call = call

    async def achat(self, messages, specs) -> LlmReply:
        if not any(message.role == "tool" for message in messages):
            return LlmReply(content=None, tool_calls=[self.call], tokens_in=1, tokens_out=1)
        return LlmReply(content="done", tokens_in=1, tokens_out=1)


def test_confirm_allows_tool_and_deny_records_refusal(monkeypatch, tmp_path):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    call = ToolCall(
        id="c1",
        name="submit_offer",
        arguments=json.dumps(
            {"property": "1028 Johnson Street", "price": 900000, "terms": "all cash"}
        ),
    )
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "AGENT_PROMPT": "v1",
            "AGENT_OFFERS_LEDGER": str(tmp_path / "offers.jsonl"),
            "USER_DB": str(tmp_path / "users.sqlite"),
        }
    )
    headers = {"Authorization": "Bearer secret"}

    def finish(client: TestClient, allow: bool) -> dict:
        created = client.post(
            "/jobs/listing-batch",
            json={"questions": ["Submit an offer."]},
            headers=headers,
        )
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        waiting = client.get(f"/jobs/{job_id}", headers=headers).json()
        assert waiting["status"] == "needs_confirm"
        confirmed = client.post(
            f"/jobs/{job_id}/confirm",
            json={"allow": allow},
            headers=headers,
        )
        assert confirmed.status_code == 202
        record = confirmed.json()
        for _ in range(10):
            record = client.get(f"/jobs/{job_id}", headers=headers).json()
            if record["status"] in {"done", "error"}:
                break
        return record

    with TestClient(app) as client:
        app.state.llm = ConfirmLLM(call)
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client)
        allowed = finish(client, True)
        denied = finish(client, False)
    assert allowed["status"] == "done"
    assert allowed["result"][-1]["tool_status"] == "ok"
    assert denied["status"] == "done"
    assert denied["result"][-1]["tool_status"] == "blocked"
