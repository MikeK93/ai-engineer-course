"""Two asks must embed at the same time. A blocking embed on the loop fails this."""

import asyncio
import time

import fakeredis
import httpx

from src.agent.adapters.api_keys import key_hash, load_keys
from tests.agent.investor_session import attach_investor
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply

EMBED_SECONDS = 0.4


class FakeLLM:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)


class SlowEmbed:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, text: str) -> list[float]:
        self.calls += 1
        time.sleep(EMBED_SECONDS)
        return [1.0, 0.0]


def test_overlapping_asks_embed_off_the_loop(monkeypatch):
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
    embed = SlowEmbed()
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    app.state.semantic_embed = embed
    headers = {"Authorization": "Bearer secret"}

    async def body() -> float:
        async with app.router.lifespan_context(app):
            await load_keys(app.state.redis, ["secret"])
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                attach_investor(app, client, digest=key_hash("secret"))
                started = time.perf_counter()
                first, second = await asyncio.gather(
                    client.post("/ask", json={"question": "What is the price?"}, headers=headers),
                    client.post("/ask", json={"question": "What is the rent?"}, headers=headers),
                )
                elapsed = time.perf_counter() - started
        assert first.status_code == 200
        assert second.status_code == 200
        assert embed.calls == 2
        return elapsed

    elapsed = asyncio.run(body())
    # Serialized embeds take about 2 * EMBED_SECONDS. Overlap finishes well under that.
    assert elapsed < EMBED_SECONDS * 1.5
