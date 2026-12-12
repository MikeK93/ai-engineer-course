"""Async memory round-trip. `arun` does not read prompt files."""

import asyncio

from src.agent.adapters.json_memory_store import JsonMemoryStore
from src.agent.app.wiring import build_agent
from src.agent.domain.types import LlmReply


class _Answer:
    async def achat(self, messages, specs) -> LlmReply:
        return LlmReply(content="The price is 2.", tokens_in=1, tokens_out=1)


def test_async_memory_round_trip_and_sync_load(tmp_path):
    store = JsonMemoryStore(tmp_path / "memory.json")

    async def body() -> None:
        await store.asave({"facts": {"focus": "oak"}})
        assert await store.aload() == {"facts": {"focus": "oak"}}

    asyncio.run(body())
    assert store.load() == {"facts": {"focus": "oak"}}


def test_arun_does_not_read_prompt_files(monkeypatch):
    agent = build_agent(
        llm=_Answer(),
        search=lambda _query, _k: [],
        environ={},
        prompt_version="v1",
        use_memory=False,
        use_critic=True,
    )

    def boom(*_args, **_kwargs):
        raise AssertionError("prompt read during arun")

    monkeypatch.setattr("src.agent.tools.registry.load_descriptions", boom)
    monkeypatch.setattr("src.agent.core.loop.load_critic_messages", boom)
    monkeypatch.setattr("src.agent.app.wiring._system", boom)
    trace = asyncio.run(agent.arun("What is the price?"))
    assert trace.stop == "answer"
    assert trace.answer == "The price is 2."
