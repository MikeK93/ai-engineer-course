"""POST /ask. A repeated stateless question does not call the model again."""

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash, load_keys
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply
from tests.agent.investor_session import attach_investor


class FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def achat(self, messages, specs) -> LlmReply:
        self.calls += 1
        return LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)


def test_ask_answers_and_cache_skips_the_model(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "API_RATE_LIMIT": "60",
            "API_RATE_WINDOW_SECONDS": "60",
        }
    )
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    headers = {"Authorization": "Bearer secret"}
    body = {"question": "What is the price?"}

    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
        first = client.post("/ask", json=body, headers=headers)
        assert first.status_code == 200
        assert first.json()["answer"] == "The price is 2."
        assert first.json()["stop"] == "answer"
        assert fake.calls == 1
        second = client.post("/ask", json=body, headers=headers)
        assert second.status_code == 200
        assert second.json()["answer"] == "The price is 2."
        assert fake.calls == 1
        remembered = client.post(
            "/ask",
            json={
                "question": "What is the price?",
                "session": {"history": [{"role": "user", "content": "earlier"}]},
            },
            headers=headers,
        )
        assert remembered.status_code == 200
        assert fake.calls == 2
        assert client.post("/v1/ask", json=body, headers=headers).status_code == 404
