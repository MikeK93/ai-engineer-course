"""LLM fallback on timeout or 5xx."""

import asyncio

import pytest

from src.agent.adapters.llm_litellm import LiteLlm, LlmUnavailable
from src.agent.domain.types import LlmReply, Message


class _Resp:
    def __init__(self, content: str) -> None:
        self.choices = [type("C", (), {"message": type("M", (), {"content": content, "tool_calls": None})()})()]
        self.usage = type("U", (), {"prompt_tokens": 1, "completion_tokens": 2})()


class _Err503(Exception):
    code = 503


def test_primary_503_calls_fallback_once():
    models: list[str] = []

    def complete(**kwargs):
        models.append(kwargs["model"])
        if kwargs["model"] == "primary":
            raise _Err503("boom")
        return _Resp("from fallback")

    llm = LiteLlm(
        model="primary",
        complete=complete,
        acomplete=complete,
        fallback_model="fallback",
    )
    reply = llm.chat([Message(role="user", content="hi")], [])
    assert isinstance(reply, LlmReply)
    assert reply.content == "from fallback"
    assert models == ["primary", "fallback"]


def test_double_fail_raises_unavailable():
    def complete(**_kwargs):
        raise _Err503("still down")

    llm = LiteLlm(
        model="primary",
        complete=complete,
        acomplete=complete,
        fallback_model="fallback",
    )
    with pytest.raises(LlmUnavailable):
        llm.chat([Message(role="user", content="hi")], [])


def test_achat_uses_same_fallback():
    models: list[str] = []

    async def acomplete(**kwargs):
        models.append(kwargs["model"])
        if kwargs["model"] == "primary":
            raise asyncio.TimeoutError
        return _Resp("async fallback")

    llm = LiteLlm(
        model="primary",
        acomplete=acomplete,
        fallback_model="fallback",
    )
    reply = asyncio.run(llm.achat([Message(role="user", content="hi")], []))
    assert reply.content == "async fallback"
    assert models == ["primary", "fallback"]


def test_astream_falls_back_when_the_stream_fails_to_open():
    models: list[str] = []
    fallback = _Script([_Chunk("saved", 3, 2)])

    def stream(**kwargs):
        models.append(kwargs["model"])
        if kwargs["model"] == "primary":
            raise _Err503("down")
        return fallback

    llm = LiteLlm(model="primary", fallback_model="fallback", stream=stream)
    items = asyncio.run(_collect(llm))
    assert [item for item in items if isinstance(item, str)] == ["saved"]
    reply = items[-1]
    assert isinstance(reply, LlmReply)
    assert reply.content == "saved"
    assert reply.tokens_in == 3
    assert reply.tokens_out == 2
    assert models == ["primary", "fallback"]
    assert fallback.closed


def test_astream_falls_back_when_reading_fails_before_a_text_delta():
    models: list[str] = []
    primary = _Script([_tool_chunk(), _Raise(TimeoutError("slow"))])
    fallback = _Script([_Chunk("saved", 3, 2)])

    def stream(**kwargs):
        models.append(kwargs["model"])
        if kwargs["model"] == "primary":
            return primary
        return fallback

    llm = LiteLlm(model="primary", fallback_model="fallback", stream=stream)
    items = asyncio.run(_collect(llm))
    assert [item for item in items if isinstance(item, str)] == ["saved"]
    reply = items[-1]
    assert isinstance(reply, LlmReply)
    assert reply.tool_calls == []
    assert reply.content == "saved"
    assert reply.tokens_in == 3
    assert reply.tokens_out == 2
    assert models == ["primary", "fallback"]
    assert primary.closed
    assert fallback.closed


def test_astream_does_not_fall_back_after_a_text_delta():
    models: list[str] = []
    primary = _Script([_Chunk("Hel", 2, 1), _Raise(_Err503("late"))])

    def stream(**kwargs):
        models.append(kwargs["model"])
        if kwargs["model"] == "primary":
            return primary
        return _Script([_Chunk("AGAIN", 9, 9)])

    llm = LiteLlm(model="primary", fallback_model="fallback", stream=stream)

    async def body():
        seen: list = []
        with pytest.raises(LlmUnavailable):
            async for item in llm.astream([Message(role="user", content="hi")], []):
                seen.append(item)
        return seen

    seen = asyncio.run(body())
    assert seen == ["Hel"]
    assert models == ["primary"]
    assert primary.closed


def test_astream_does_not_fall_back_on_a_client_error():
    models: list[str] = []

    def stream(**kwargs):
        models.append(kwargs["model"])
        raise _Err400("bad request")

    llm = LiteLlm(model="primary", fallback_model="fallback", stream=stream)
    with pytest.raises(_Err400):
        asyncio.run(_collect(llm))
    assert models == ["primary"]


def test_astream_closes_the_upstream_when_the_turn_finishes():
    script = _Script([_Chunk("Hi", 2, 1, finish_reason="stop")])
    llm = LiteLlm(model="primary", stream=lambda **_kwargs: script)
    items = asyncio.run(_collect(llm))
    assert items[0] == "Hi"
    assert isinstance(items[-1], LlmReply)
    assert script.closed


def test_astream_closes_the_upstream_when_the_caller_stops():
    script = _Script([_Chunk("Hel", 1, 1), _Chunk("lo", 2, 1)])
    llm = LiteLlm(model="primary", fallback_model="fallback", stream=lambda **_kwargs: script)

    async def body():
        async for _item in llm.astream([Message(role="user", content="hi")], []):
            break

    asyncio.run(body())
    assert script.closed


def test_astream_closes_the_upstream_when_the_caller_cancels():
    models: list[str] = []
    hold = _Hold()
    script = _Script([_Chunk("Hel", 1, 1), hold])

    def stream(**kwargs):
        models.append(kwargs["model"])
        if kwargs["model"] != "primary":
            return _Script([_Chunk("AGAIN", 1, 1)])
        return script

    llm = LiteLlm(model="primary", fallback_model="fallback", stream=stream)

    async def body():
        agen = llm.astream([Message(role="user", content="hi")], [])
        saw = asyncio.Event()

        async def read():
            async for item in agen:
                assert item == "Hel"
                saw.set()

        task = asyncio.create_task(read())
        await asyncio.wait_for(saw.wait(), timeout=1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert script.closed
        assert models == ["primary"]

    asyncio.run(body())


class _Err400(Exception):
    status_code = 400


class _Raise:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc


class _Hold:
    def __init__(self) -> None:
        self.release = asyncio.Event()


class _Fn:
    def __init__(self) -> None:
        self.name = "search_corpus"
        self.arguments = '{"query":'


class _Frag:
    def __init__(self) -> None:
        self.index = 0
        self.id = "call-1"
        self.function = _Fn()


class _Delta:
    def __init__(self, content: str | None, tool_calls: list | None = None) -> None:
        self.content = content
        self.tool_calls = tool_calls


class _Choice:
    def __init__(self, content: str | None, tool_calls: list | None = None, finish_reason: str | None = None) -> None:
        self.delta = _Delta(content, tool_calls)
        self.finish_reason = finish_reason


class _Chunk:
    def __init__(
        self,
        content: str | None,
        tokens_in: int = 1,
        tokens_out: int = 1,
        tool_calls: list | None = None,
        finish_reason: str | None = None,
    ) -> None:
        self.choices = [_Choice(content, tool_calls, finish_reason)]
        self.usage = type("U", (), {"prompt_tokens": tokens_in, "completion_tokens": tokens_out})()


def _tool_chunk() -> _Chunk:
    return _Chunk(None, 100, 100, tool_calls=[_Frag()])


class _Script:
    def __init__(self, steps: list) -> None:
        self._steps = list(steps)
        self.closed = False
        self._i = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._i >= len(self._steps):
            raise StopAsyncIteration
        step = self._steps[self._i]
        self._i += 1
        if isinstance(step, _Raise):
            raise step.exc
        if isinstance(step, _Hold):
            await step.release.wait()
            raise StopAsyncIteration
        return step

    async def aclose(self):
        self.closed = True


async def _collect(llm: LiteLlm) -> list:
    return [item async for item in llm.astream([Message(role="user", content="hi")], [])]