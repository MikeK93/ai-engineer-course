"""Confirm parks on Redis. Resume rebuilds from the checkpoint; the tool runs once."""

import asyncio
import json

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.adapters.job_store import create, get, update
from src.agent.app.api import create_app
from src.agent.app.job_runner import run_job
from src.agent.domain.types import LlmReply, ToolCall
from tests.agent.investor_session import attach_investor


class ConfirmLLM:
    def __init__(self, call: ToolCall) -> None:
        self.call = call
        self.tool_rounds = 0

    async def achat(self, messages, specs) -> LlmReply:
        if not any(message.role == "tool" for message in messages):
            return LlmReply(content=None, tool_calls=[self.call], tokens_in=1, tokens_out=1)
        self.tool_rounds += 1
        return LlmReply(content="done", tokens_in=1, tokens_out=1)


def _offer_call() -> ToolCall:
    return ToolCall(
        id="c1",
        name="submit_offer",
        arguments=json.dumps(
            {"property": "1028 Johnson Street", "price": 900000, "terms": "all cash"}
        ),
    )


def test_get_shows_pending_tool_without_checkpoint(monkeypatch, tmp_path):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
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

    with TestClient(app) as client:
        app.state.llm = ConfirmLLM(_offer_call())
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client)
        created = client.post(
            "/jobs/listing-batch",
            json={"questions": ["Submit an offer."]},
            headers=headers,
        )
        job_id = created.json()["job_id"]
        waiting = client.get(f"/jobs/{job_id}", headers=headers).json()

    assert waiting["status"] == "needs_confirm"
    assert waiting["pending_tool"]["name"] == "submit_offer"
    assert waiting["pending_tool"]["args"]["property"] == "1028 Johnson Street"
    assert waiting["decision"] is None
    assert "checkpoint" not in waiting
    assert "questions" not in waiting
    assert "effect_started" not in waiting


def test_runner_resume_from_redis_runs_tool_once(monkeypatch, tmp_path):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    ledger = tmp_path / "offers.jsonl"
    env = {
        "REDIS_URL": "redis://example/0",
        "API_KEY_BUDGET_USD": "10",
        "AGENT_PROMPT": "v1",
        "AGENT_OFFERS_LEDGER": str(ledger),
        "AGENT_AUTONOMY": "confirm",
    }
    llm = ConfirmLLM(_offer_call())

    async def body() -> None:
        job = await create(
            redis,
            kind="listing-batch",
            total=1,
            questions=["Submit an offer."],
        )
        await run_job(redis, env, llm, None, job["id"])
        paused = await get(redis, job["id"])
        assert paused["status"] == "needs_confirm"
        assert paused["checkpoint"] is not None
        assert paused["pending_tool"]["name"] == "submit_offer"
        assert not ledger.exists()

        # Drop every Python agent object: only Redis remains.
        await update(redis, job["id"], decision="allow")
        await run_job(redis, env, ConfirmLLM(_offer_call()), None, job["id"])
        first = await get(redis, job["id"])
        assert first["status"] == "done"
        assert first["result"][-1]["tool_status"] == "ok"
        assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1

        await update(redis, job["id"], status="needs_confirm", decision="allow", effect_started=True)
        await run_job(redis, env, ConfirmLLM(_offer_call()), None, job["id"])
        again = await get(redis, job["id"])
        assert again["status"] == "error"
        assert "already started" in (again["error"] or "")
        assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1

    asyncio.run(body())


def test_confirm_continues_later_questions(monkeypatch, tmp_path):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )

    class MixedLLM:
        async def achat(self, messages, specs) -> LlmReply:
            question = next(
                (m.content for m in reversed(messages) if m.role == "user"),
                "",
            )
            if "Submit" in question and not any(m.role == "tool" for m in messages):
                return LlmReply(content=None, tool_calls=[_offer_call()], tokens_in=1, tokens_out=1)
            if any(m.role == "tool" for m in messages):
                return LlmReply(content="offer done", tokens_in=1, tokens_out=1)
            return LlmReply(content=f"ok {question}", tokens_in=1, tokens_out=1)

    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "AGENT_PROMPT": "v1",
            "AGENT_OFFERS_LEDGER": str(tmp_path / "offers.jsonl"),
            "USER_DB": str(tmp_path / "users2.sqlite"),
        }
    )
    headers = {"Authorization": "Bearer secret"}

    with TestClient(app) as client:
        app.state.llm = MixedLLM()
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client)
        created = client.post(
            "/jobs/listing-batch",
            json={"questions": ["Submit an offer.", "price of A"]},
            headers=headers,
        )
        job_id = created.json()["job_id"]
        waiting = client.get(f"/jobs/{job_id}", headers=headers).json()
        assert waiting["status"] == "needs_confirm"
        assert waiting["processed"] == 1
        confirmed = client.post(f"/jobs/{job_id}/confirm", json={"allow": True}, headers=headers)
        assert confirmed.status_code == 202
        body = confirmed.json()
        for _ in range(10):
            body = client.get(f"/jobs/{job_id}", headers=headers).json()
            if body["status"] in {"done", "error"}:
                break
        assert body["status"] == "done"
        assert body["processed"] == 2
        assert len(body["result"]) == 2
        assert body["result"][0]["tool_status"] == "ok"
        assert body["result"][1].get("answer")
