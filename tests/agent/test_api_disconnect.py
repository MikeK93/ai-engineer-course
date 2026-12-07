"""A cancelled stream request cancels the in-flight model call."""

import asyncio

import fakeredis
import httpx

from src.agent.adapters.api_keys import load_keys
from src.agent.app.api import create_app, get_llm


class FakeLLM:
    def __init__(self) -> None:
        self.started = False
        self.cancelled = False

    async def achat(self, messages, specs):
        self.started = True
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            self.cancelled = True
            raise


def test_cancelled_request_records_cancel(monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: redis,
    )
    app = create_app(environ={"REDIS_URL": "redis://example/0", "API_KEY_BUDGET_USD": "10"})
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake

    async def body() -> None:
        async with app.router.lifespan_context(app):
            await load_keys(app.state.redis, ["secret"])
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                task = asyncio.create_task(
                    client.post(
                        "/v1/ask/stream",
                        json={"question": "What is the price?"},
                        headers={"Authorization": "Bearer secret"},
                    )
                )
                for _ in range(100):
                    if fake.started:
                        break
                    await asyncio.sleep(0.01)
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                await asyncio.sleep(0.05)
        assert fake.cancelled is True
        leftover = [item for item in asyncio.all_tasks() if item is not asyncio.current_task() and not item.done()]
        assert leftover == []

    asyncio.run(body())
