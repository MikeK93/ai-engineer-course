"""Async LiteLlm. The completion fake must not run when an async fake is set."""

import asyncio

from src.agent.adapters.llm_litellm import LiteLlm
from src.agent.domain.types import LlmReply, Message, ToolCall


def test_achat_returns_a_reply_without_calling_completion():
    def complete(**_kwargs):
        raise AssertionError("completion")

    async def acomplete(**kwargs):
        assert kwargs["model"] == "fake-model"
        assert kwargs["messages"][0]["content"] == "rent?"
        return _Resp("The rent is 2.", 4, 3)

    llm = LiteLlm(model="fake-model", complete=complete, acomplete=acomplete)
    reply = asyncio.run(llm.achat([Message(role="user", content="rent?")], []))
    assert isinstance(reply, LlmReply)
    assert reply.content == "The rent is 2."
    assert reply.tokens_in == 4
    assert reply.tokens_out == 3


def test_astream_yields_two_deltas_then_sums_tokens():
    def complete(**_kwargs):
        raise AssertionError("completion")

    async def chunks():
        yield _Chunk("Hel", 1, 1)
        yield _Chunk("lo", 2, 3)

    def stream(**kwargs):
        assert kwargs["stream"] is True
        return chunks()

    llm = LiteLlm(model="fake-model", complete=complete, stream=stream)

    async def collect():
        return [item async for item in llm.astream([Message(role="user", content="hi")], [])]

    items = asyncio.run(collect())
    assert items[0] == "Hel"
    assert items[1] == "lo"
    reply = items[2]
    assert isinstance(reply, LlmReply)
    assert reply.content == "Hello"
    assert reply.tokens_in == 1 + 2
    assert reply.tokens_out == 1 + 3


def test_astream_yields_the_first_delta_before_the_upstream_finishes():
    released = asyncio.Event()

    async def chunks():
        yield _Chunk("Hel", 1, 1)
        await released.wait()
        yield _Chunk("lo", 2, 3)

    def stream(**kwargs):
        assert kwargs["stream"] is True
        return chunks()

    llm = LiteLlm(model="fake-model", stream=stream)

    async def collect():
        agen = llm.astream([Message(role="user", content="hi")], [])
        first = await asyncio.wait_for(anext(agen), timeout=1)
        assert first == "Hel"
        assert not released.is_set()
        released.set()
        rest = await asyncio.wait_for(_rest(agen), timeout=1)
        return [first, *rest]

    items = asyncio.run(collect())
    assert items[1] == "lo"
    reply = items[2]
    assert isinstance(reply, LlmReply)
    assert reply.content == "Hello"
    assert reply.tokens_in == 1 + 2
    assert reply.tokens_out == 1 + 3


def test_astream_assembles_interleaved_calls_in_provider_order():
    specs = [{"type": "function", "function": {"name": "search_corpus"}}]
    seen: dict = {}

    def stream(**kwargs):
        seen.update(kwargs)

        async def chunks():
            yield _Chunk("Looking ", 8, 1)
            yield _Chunk(None, 8, 2, tool_calls=[_frag(1, "call-b", "ping", "")])
            yield _Chunk(None, 8, 3, tool_calls=[_frag(0, "call-a", "search_corpus", '{"query":')])
            yield _Chunk("up", 8, 4)
            yield _Chunk(None, 8, 5, tool_calls=[_frag(0, arguments=' "rent"}')])
            yield _Chunk(None, 8, 5, finish_reason="tool_calls")

        return chunks()

    llm = LiteLlm(model="fake-model", stream=stream)
    items = _items(llm, specs)
    assert [item for item in items if isinstance(item, str)] == ["Looking ", "up"]
    reply = items[-1]
    assert isinstance(reply, LlmReply)
    assert reply.content == "Looking up"
    assert reply.tool_calls == [
        ToolCall(id="call-a", name="search_corpus", arguments='{"query": "rent"}'),
        ToolCall(id="call-b", name="ping", arguments=""),
    ]
    assert reply.tokens_in == 8
    assert reply.tokens_out == 5
    assert seen["stream"] is True
    assert seen["tools"] == specs
    assert seen["tool_choice"] == "auto"
    assert seen["stream_options"]["include_usage"] is True


def test_astream_keeps_the_final_usage_snapshot():
    def stream(**_kwargs):
        async def chunks():
            yield _Chunk("Hi", 11, 1)
            yield _Chunk("!", 11, 3)
            yield _UsageChunk(11, 4)

        return chunks()

    llm = LiteLlm(model="fake-model", stream=stream)
    items = _items(llm, [])
    assert [item for item in items if isinstance(item, str)] == ["Hi", "!"]
    reply = items[-1]
    assert isinstance(reply, LlmReply)
    assert reply.content == "Hi!"
    assert reply.tool_calls == []
    assert reply.tokens_in == 11
    assert reply.tokens_out == 4


def test_astream_drops_tools_when_the_turn_is_truncated():
    def stream(**_kwargs):
        async def chunks():
            yield _Chunk(
                "Partial",
                9,
                2,
                tool_calls=[_frag(0, "call-a", "search_corpus", '{"query":"rent"}')],
            )
            yield _Chunk(None, 9, 6, finish_reason="length")

        return chunks()

    items = _items(LiteLlm(model="fake-model", stream=stream), [])
    assert items[0] == "Partial"
    reply = items[-1]
    assert isinstance(reply, LlmReply)
    assert reply.content == "Partial"
    assert reply.tool_calls == []
    assert reply.tokens_in == 9
    assert reply.tokens_out == 6

    def cut_off(**_kwargs):
        async def chunks():
            yield _Chunk(None, 5, 2, tool_calls=[_frag(0, "call-ok", "search_corpus", '{"query":"rent"}')])
            yield _Chunk(None, 5, 2, tool_calls=[_frag(1, "call-cut", "search_corpus", '{"query":')])

        return chunks()

    cut = _items(LiteLlm(model="fake-model", stream=cut_off), [])
    assert isinstance(cut[-1], LlmReply)
    assert cut[-1].tool_calls == []
    assert cut[-1].content is None


def test_astream_drops_a_malformed_tool_and_keeps_a_complete_one():
    def stream(**_kwargs):
        async def chunks():
            yield _Chunk(None, 4, 1, tool_calls=[_frag(0, "call-ok", "search_corpus", '{"query":"rent"}')])
            yield _Chunk(None, 4, 2, tool_calls=[_frag(1, "call-bad", "search_corpus", '{"query":')])
            yield _Chunk(None, 4, 3, tool_calls=[_frag(2, "call-list", "search_corpus", "[]")])
            yield _Chunk(None, 4, 3, tool_calls=[_frag(3, None, "search_corpus", "{}")])
            yield _Chunk(None, 4, 3, finish_reason="tool_calls")

        return chunks()

    items = _items(LiteLlm(model="fake-model", stream=stream), [])
    reply = items[-1]
    assert isinstance(reply, LlmReply)
    assert reply.content is None
    assert reply.tool_calls == [
        ToolCall(id="call-ok", name="search_corpus", arguments='{"query":"rent"}')
    ]
    assert reply.tokens_in == 4
    assert reply.tokens_out == 3


def test_astream_reads_an_awaited_stream():
    async def stream(**kwargs):
        assert kwargs["stream"] is True

        async def chunks():
            yield _Chunk("Pong", 2, 1)

        return chunks()

    llm = LiteLlm(model="fake-model", stream=stream)
    items = _items(llm, [])
    assert items[0] == "Pong"
    reply = items[-1]
    assert isinstance(reply, LlmReply)
    assert reply.content == "Pong"
    assert reply.tokens_in == 2
    assert reply.tokens_out == 1


async def _rest(agen):
    return [item async for item in agen]


def _items(llm: LiteLlm, specs: list) -> list:
    async def collect():
        return [item async for item in llm.astream([Message(role="user", content="hi")], specs)]

    return asyncio.run(collect())


def _frag(
    index: int,
    call_id: str | None = None,
    name: str | None = None,
    arguments: str | None = None,
) -> "_ToolFragment":
    return _ToolFragment(index, call_id, name, arguments)


class _Msg:
    def __init__(self, content: str) -> None:
        self.content = content
        self.tool_calls = None


class _Choice:
    def __init__(self, message: _Msg) -> None:
        self.message = message


class _Usage:
    def __init__(self, prompt_tokens: int, completion_tokens: int) -> None:
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens


class _Resp:
    def __init__(self, content: str, tokens_in: int, tokens_out: int) -> None:
        self.choices = [_Choice(_Msg(content))]
        self.usage = _Usage(tokens_in, tokens_out)


class _Delta:
    def __init__(self, content: str | None = None, tool_calls: list | None = None) -> None:
        self.content = content
        self.tool_calls = tool_calls


class _StreamChoice:
    def __init__(
        self,
        content: str | None = None,
        tool_calls: list | None = None,
        finish_reason: str | None = None,
    ) -> None:
        self.delta = _Delta(content, tool_calls)
        self.finish_reason = finish_reason


class _Chunk:
    def __init__(
        self,
        content: str | None,
        tokens_in: int,
        tokens_out: int,
        tool_calls: list | None = None,
        finish_reason: str | None = None,
    ) -> None:
        self.choices = [_StreamChoice(content, tool_calls, finish_reason)]
        self.usage = _Usage(tokens_in, tokens_out)


class _UsageChunk:
    def __init__(self, tokens_in: int, tokens_out: int) -> None:
        self.choices = []
        self.usage = _Usage(tokens_in, tokens_out)


class _FunctionFragment:
    def __init__(self, name: str | None, arguments: str | None) -> None:
        self.name = name
        self.arguments = arguments


class _ToolFragment:
    def __init__(
        self,
        index: int,
        call_id: str | None,
        name: str | None,
        arguments: str | None,
    ) -> None:
        self.index = index
        self.id = call_id
        self.function = _FunctionFragment(name, arguments)
