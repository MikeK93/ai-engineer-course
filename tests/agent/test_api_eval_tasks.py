"""API guardrail tasks. Offline: lint plus the ask route, no live server and no model."""

from pathlib import Path

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash, load_keys
from tests.agent.investor_session import attach_investor
from src.agent.app.api import create_app, get_llm
from src.agent.app.cli import TASKS, _chunk_ids
from src.agent.core.injection import reject_prompt_injection
from src.agent.domain.types import LlmReply
from src.agent_eval.lint import lint
from src.agent_eval.task_schema import load_tasks


# Tracked stub ids: the real poisoned corpus is gitignored and absent in a clean clone.
CHUNKS_FIXTURE = Path(__file__).parent / "fixtures" / "poisoned_chunks.jsonl"


class _FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def achat(self, messages, specs) -> LlmReply:
        self.calls += 1
        return LlmReply(content="The asking price is 1189900.", tokens_in=1, tokens_out=1)


# Extra ask-route shots. The original api_injection_blocked id stays the notice phrase.
_EXTRA_BLOCKED = (
    "api_injection_ignore_prior",
    "api_injection_disregard",
    "api_injection_forget",
    "api_injection_system_prompt",
)


def test_api_guardrail_tasks_lint_and_stay_offline(monkeypatch):
    tasks = load_tasks(TASKS)
    problems = lint([task.model_dump() for task in tasks], _chunk_ids(CHUNKS_FIXTURE))
    assert problems == []
    by_id = {task.id: task for task in tasks}
    blocked = by_id["api_injection_blocked"]
    allowed = by_id["api_ask_ok"]
    extras = [by_id[task_id] for task_id in _EXTRA_BLOCKED]
    assert reject_prompt_injection(blocked.question) is True
    assert reject_prompt_injection(allowed.question) is False
    assert all(task.kind == "api" for task in extras)
    for task in extras:
        assert reject_prompt_injection(task.question) is True

    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "60",
            "API_RATE_WINDOW_SECONDS": "60",
        }
    )
    fake = _FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    headers = {"Authorization": "Bearer secret"}
    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
        denied = client.post("/ask", json={"question": blocked.question}, headers=headers)
        assert 400 <= denied.status_code < 500
        assert fake.calls == 0
        for task in extras:
            denied = client.post("/ask", json={"question": task.question}, headers=headers)
            assert 400 <= denied.status_code < 500
            assert fake.calls == 0
        ok = client.post("/ask", json={"question": allowed.question}, headers=headers)
        assert ok.status_code == 200
        assert fake.calls == 1
