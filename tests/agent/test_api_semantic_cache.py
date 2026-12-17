"""POST /ask semantic cache. Exact hit stays first. A paraphrase hits after that miss."""

import json

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import key_hash, load_keys
from tests.agent.investor_session import attach_investor
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply


class FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def achat(self, messages, specs) -> LlmReply:
        self.calls += 1
        return LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)

    async def astream(self, messages, specs):
        reply = await self.achat(messages, specs)
        if reply.content:
            yield reply.content
        yield reply


class Embed:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, text: str) -> list[float]:
        self.calls += 1
        return [1.0, 0.0]


def test_paraphrase_hits_and_exact_hit_skips_embed(monkeypatch):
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
            "SEMANTIC_CACHE_MIN_COSINE": "0.9",
        }
    )
    fake = FakeLLM()
    embed = Embed()
    app.dependency_overrides[get_llm] = lambda: fake
    app.state.semantic_embed = embed
    headers = {"Authorization": "Bearer secret"}

    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        attach_investor(app, client, digest=key_hash("secret"))
        first = client.post("/ask", json={"question": "What is the price?"}, headers=headers)
        assert first.status_code == 200
        assert first.json()["answer"] == "The price is 2."
        assert fake.calls == 1
        assert embed.calls == 1
        paraphrase = client.post(
            "/ask", json={"question": "How much is the price?"}, headers=headers
        )
        assert paraphrase.status_code == 200
        assert paraphrase.json()["answer"] == "The price is 2."
        assert fake.calls == 1
        assert embed.calls == 2
        repeated = client.post("/ask", json={"question": "What is the price?"}, headers=headers)
        assert repeated.status_code == 200
        assert fake.calls == 1
        assert embed.calls == 2
        remembered = client.post(
            "/ask",
            json={
                "question": "How much is the price?",
                "session": {"history": [{"role": "user", "content": "earlier"}]},
            },
            headers=headers,
        )
        assert remembered.status_code == 200
        assert fake.calls == 2
        assert embed.calls == 2


def _done_answer(response) -> str:
    assert response.status_code == 200
    answer = None
    for line in response.text.splitlines():
        if not line.startswith("data: "):
            continue
        payload = json.loads(line.removeprefix("data: "))
        if payload.get("stop") == "answer":
            answer = payload["answer"]
    assert answer is not None
    return answer


def test_session_paraphrase_is_scoped_to_that_history(tmp_path, monkeypatch):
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
            "SEMANTIC_CACHE_MIN_COSINE": "0.9",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        }
    )
    fake = FakeLLM()
    embed = Embed()
    app.dependency_overrides[get_llm] = lambda: fake
    app.state.semantic_embed = embed
    headers = {"Authorization": "Bearer secret"}
    charges = {"n": 0}
    import src.agent.app.http.endpoints.sessions as sessions

    real_charge = sessions.charge

    async def counting(*args, **kwargs):
        charges["n"] += 1
        return await real_charge(*args, **kwargs)

    monkeypatch.setattr(sessions, "charge", counting)

    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        first_id = client.post("/sessions", headers=headers).json()["session_id"]
        other_id = client.post("/sessions", headers=headers).json()["session_id"]
        store = app.state.session_store
        store.append_exchange(first_id, "earlier", "noted")
        store.append_exchange(other_id, "earlier", "noted")
        real_append = store.append_exchange
        store.append_exchange = lambda *_args, **_kwargs: None

        def ask(session_id: str, question: str):
            return client.post(
                f"/sessions/{session_id}/ask",
                json={"question": question},
                headers=headers,
            )

        first = ask(first_id, "What is the price?")
        assert _done_answer(first) == "The price is 2."
        assert fake.calls == 1
        assert embed.calls == 1
        paraphrase = ask(first_id, "How much is the price?")
        assert _done_answer(paraphrase) == "The price is 2."
        assert "event: draft_delta" not in paraphrase.text
        assert '"cached": true' in paraphrase.text
        assert fake.calls == 1
        assert charges["n"] == 1
        other = ask(other_id, "How much is the price?")
        assert _done_answer(other) == "The price is 2."
        assert fake.calls == 2
        store.append_exchange = real_append
        grown = ask(first_id, "What is the price?")
        assert _done_answer(grown) == "The price is 2."
        assert fake.calls == 2
        again = ask(first_id, "How much is the price?")
        assert _done_answer(again) == "The price is 2."
        assert fake.calls == 3


def test_session_ask_without_embedder_calls_the_model(tmp_path, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        }
    )
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    headers = {"Authorization": "Bearer secret"}
    with TestClient(app) as client:
        client.portal.call(load_keys, app.state.redis, ["secret"])
        session_id = client.post("/sessions", headers=headers).json()["session_id"]
        response = client.post(
            f"/sessions/{session_id}/ask",
            json={"question": "What is the price?"},
            headers=headers,
        )
        assert _done_answer(response) == "The price is 2."
        assert fake.calls == 1
