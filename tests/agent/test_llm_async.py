"""Async LiteLlm. The completion fake must not run when an async fake is set."""

import asyncio

from src.agent.adapters.llm_litellm import LiteLlm
from src.agent.domain.types import LlmReply, Message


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
    def __init__(self, content: str) -> None:
        self.content = content


class _StreamChoice:
    def __init__(self, content: str) -> None:
        self.delta = _Delta(content)


class _Chunk:
    def __init__(self, content: str, tokens_in: int, tokens_out: int) -> None:
        self.choices = [_StreamChoice(content)]
        self.usage = _Usage(tokens_in, tokens_out)
