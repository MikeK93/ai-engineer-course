"""A cancelled stream request cancels the in-flight model call."""

import asyncio
from datetime import datetime, timezone

import fakeredis
import httpx

from src.agent.adapters.api_keys import key_hash, load_keys
from src.agent.adapters.mcp_client import McpArgs, McpResult
from src.agent.app.api import create_app, get_llm
from src.agent.app.config import PRICE_IN, PRICE_OUT
from src.agent.app.http.live import Spend, live_events
from src.agent.app.http.utils.abort_cost import abort_usd
from src.agent.adapters.structured_log import AdmitContext
from src.agent.domain.stream import DraftDelta
from src.agent.domain.trace import Trace
from src.agent.domain.types import LlmReply, ToolCall, ToolOutcome
from src.agent.tools.registry import ToolSpec
from tests.agent.investor_session import attach_investor


class FakeLLM:
    def __init__(self) -> None:
        self.started = False
        self.cancelled = False
        self.calls = 0

    async def astream(self, messages, specs):
        self.calls += 1
        self.started = True
        if self.calls > 1:
            yield "The price is 2."
            yield LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)
            return
        try:
            await asyncio.sleep(30)
            yield "late"
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    async def achat(self, messages, specs):
        raise AssertionError("stream path")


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
                user_id = attach_investor(app, client, digest=key_hash("secret"))
                task = asyncio.create_task(
                    client.post(
                        "/ask/stream",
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
                day = datetime.now(timezone.utc).date().isoformat()
                spent = float(await app.state.redis.get(f"budget:browser:{user_id}:{day}"))
                question = "What is the price?"
                assert abs(spent - abort_usd(question, "", price_in=PRICE_IN, price_out=PRICE_OUT)) < 1e-12
                assert await app.state.redis.keys("sresp:v1:*") == []
                assert await app.state.redis.keys("ssem:v1:*") == []
                follow = await client.post(
                    "/ask/stream",
                    json={"question": question},
                    headers={"Authorization": "Bearer secret"},
                )
                assert follow.status_code == 200
                assert "event: draft_delta" in follow.text
                assert '"cached": false' in follow.text
        assert fake.cancelled is True
        assert fake.calls == 2
        leftover = [item for item in asyncio.all_tasks() if item is not asyncio.current_task() and not item.done()]
        assert leftover == []

    asyncio.run(body())


def _app(monkeypatch, tmp_path, llm):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
        }
    )
    app.dependency_overrides[get_llm] = lambda: llm
    return app


class _HoldLLM:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.cancelled = False

    async def astream(self, messages, specs):
        self.started.set()
        try:
            await asyncio.sleep(30)
            yield "late"
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    async def achat(self, messages, specs):
        raise AssertionError("stream path")


def test_session_disconnect_during_the_model_writes_nothing(monkeypatch, tmp_path):
    fake = _HoldLLM()
    app = _app(monkeypatch, tmp_path, fake)
    headers = {"Authorization": "Bearer secret"}

    async def body() -> None:
        async with app.router.lifespan_context(app):
            await load_keys(app.state.redis, ["secret"])
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                created = await client.post("/sessions", headers=headers)
                session_id = created.json()["session_id"]
                task = asyncio.create_task(
                    client.post(
                        f"/sessions/{session_id}/ask",
                        json={"question": "What is the price?"},
                        headers=headers,
                    )
                )
                await asyncio.wait_for(fake.started.wait(), 2)
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                for _ in range(200):
                    if fake.cancelled and await app.state.redis.keys("session:*:slot") == []:
                        break
                    await asyncio.sleep(0.01)
                assert fake.cancelled is True
                assert app.state.session_store.load(session_id) == []
                assert await app.state.redis.keys("session:*:slot") == []
                assert await app.state.redis.keys("ssem:v1:*") == []

    asyncio.run(body())


class _BlockingTool:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.cancelled = False
        self.finished = False
        self._models: dict = {}

    def function_specs(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "search_corpus",
                    "description": "search",
                    "parameters": {"type": "object", "properties": {"query": {"type": "string"}}},
                },
            }
        ]

    def set_evidence_models(self, models) -> None:
        self._models = dict(models)

    def tool_specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="search_corpus",
                args_model=McpArgs,
                tool_result=self._models.get("search_corpus", McpResult),
                safe=True,
                side_effect=False,
                untrusted=True,
                provides_evidence=False,
            )
        ]

    async def acall(self, name, args, deadline):
        self.started.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        self.finished = True
        return ToolOutcome(text="[]", status="ok")

    def call(self, name, args, deadline):
        raise AssertionError("stream path")

    def close(self) -> None:
        self.release.set()


class _ToolLLM:
    async def astream(self, messages, specs):
        yield LlmReply(
            content=None,
            tool_calls=[ToolCall(id="c1", name="search_corpus", arguments='{"query":"price"}')],
            tokens_in=1,
            tokens_out=1,
        )

    async def achat(self, messages, specs):
        raise AssertionError("stream path")


def test_session_disconnect_during_the_tool_cancels_it(monkeypatch, tmp_path):
    tool = _BlockingTool()
    app = _app(monkeypatch, tmp_path, _ToolLLM())
    headers = {"Authorization": "Bearer secret"}

    async def body() -> None:
        async with app.router.lifespan_context(app):
            app.state.mcp = tool
            await load_keys(app.state.redis, ["secret"])
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                created = await client.post("/sessions", headers=headers)
                session_id = created.json()["session_id"]
                task = asyncio.create_task(
                    client.post(
                        f"/sessions/{session_id}/ask",
                        json={"question": "What is the price?"},
                        headers=headers,
                    )
                )
                await asyncio.wait_for(tool.started.wait(), 2)
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                for _ in range(200):
                    if tool.cancelled and await app.state.redis.keys("session:*:slot") == []:
                        break
                    await asyncio.sleep(0.01)
                assert tool.cancelled is True
                assert tool.finished is False
                assert app.state.session_store.load(session_id) == []
                assert await app.state.redis.keys("session:*:slot") == []
                assert await app.state.redis.keys("sresp:v1:*") == []
                assert await app.state.redis.keys("ssem:v1:*") == []

    asyncio.run(body())


def test_disconnect_after_commit_keeps_the_exchange(monkeypatch, tmp_path):
    monkeypatch.setenv("GATEWAY_LOG_DIR", str(tmp_path))
    saved: list[str] = []

    class Agent:
        def __init__(self) -> None:
            self.trace = None

        async def astream(self, question, session=None):
            yield DraftDelta(text="hi")
            self.trace = Trace(
                question=question, answer="hi", stop="answer", tokens_in=1, tokens_out=1, usd=0.000001
            )

    async def persist(trace: Trace) -> bool:
        saved.append(trace.answer or "")
        return True

    async def bill(_usd: float) -> None:
        return None

    async def run() -> None:
        gen = live_events(
            Agent(),
            "hello",
            None,
            guardrails_ms=1,
            spend=Spend(AdmitContext(1, 0.0, 10.0)),
            persist=persist,
            bill=bill,
            price_in=PRICE_IN,
            price_out=PRICE_OUT,
        )
        async for frame in gen:
            if frame.startswith("event: done"):
                break

    asyncio.run(run())
    assert saved == ["hi"]


def test_disconnect_before_commit_charges_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("GATEWAY_LOG_DIR", str(tmp_path))
    saved: list[str] = []
    billed: list[float] = []

    class Agent:
        def __init__(self) -> None:
            self.trace = None

        async def astream(self, question, session=None):
            yield DraftDelta(text="partial")
            await asyncio.Event().wait()

    async def persist(trace: Trace) -> bool:
        saved.append(trace.answer or "")
        return True

    async def bill(usd: float) -> None:
        billed.append(usd)

    async def run() -> None:
        gen = live_events(
            Agent(),
            "hello",
            None,
            guardrails_ms=1,
            spend=Spend(AdmitContext(1, 0.0, 10.0)),
            persist=persist,
            bill=bill,
            price_in=PRICE_IN,
            price_out=PRICE_OUT,
        )
        async for frame in gen:
            if "draft_delta" in frame:
                break

    asyncio.run(run())
    assert saved == []
    assert billed == [abort_usd("hello", "partial", price_in=PRICE_IN, price_out=PRICE_OUT)]
