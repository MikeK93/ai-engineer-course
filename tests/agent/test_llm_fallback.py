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