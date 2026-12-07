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
