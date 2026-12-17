"""Cost formula for the litellm adapter. The live smoke does not run in the suite."""

import asyncio
import json
import os

import pytest

from src.agent.app.config import PRICE_IN, PRICE_OUT
from src.agent.adapters.llm_litellm import LiteLlm, usd_cost
from src.agent.domain.ports import LlmPort
from src.agent.domain.types import LlmReply, Message, ToolCall


def test_usd_cost_is_token_counts_times_price_per_million():
    assert usd_cost(1_000_000, 0, PRICE_IN, PRICE_OUT) == pytest.approx(PRICE_IN)
    assert usd_cost(0, 1_000_000, PRICE_IN, PRICE_OUT) == pytest.approx(PRICE_OUT)
    assert usd_cost(2_000_000, 500_000, PRICE_IN, PRICE_OUT) == pytest.approx(2 * PRICE_IN + 0.5 * PRICE_OUT)
    assert usd_cost(0, 0, PRICE_IN, PRICE_OUT) == 0.0


def test_chat_maps_a_tool_call_without_calling_the_network():
    seen = {}

    def complete(**kwargs):
        seen.update(kwargs)
        return _Completion(
            choices=[
                _Choice(
                    _Message(
                        content=None,
                        tool_calls=[
                            _ToolCall(
                                "call-1",
                                _Function("search_corpus", '{"query": "price"}'),
                            )
                        ],
                    )
                )
            ],
            usage=_Usage(11, 4),
        )

    llm = LiteLlm(model="openrouter/openai/gpt-4o-mini", complete=complete)
    assert isinstance(llm, LlmPort)
    reply = llm.chat(
        [Message(role="user", content="What is the price?")],
        [{"type": "function", "function": {"name": "search_corpus"}}],
    )
    assert reply.tool_calls == [ToolCall(id="call-1", name="search_corpus", arguments='{"query": "price"}')]
    assert reply.tokens_in == 11
    assert reply.tokens_out == 4
    assert reply.content is None
    assert seen["model"] == "openrouter/openai/gpt-4o-mini"
    assert seen["temperature"] == 0
    assert "api_key" not in seen or seen["api_key"] is None


@pytest.mark.skipif(os.environ.get("AGENT_LIVE_LLM") != "1", reason="manual live smoke; set AGENT_LIVE_LLM=1")
def test_live_openrouter_smoke():
    from dotenv import load_dotenv

    from src.agent.app.config import load_agent_config

    load_dotenv()
    cfg = load_agent_config()
    if not cfg.api_key:
        pytest.skip("OPENROUTER_API_KEY is missing")
    llm = LiteLlm(model=cfg.model, api_key=cfg.api_key)
    reply = llm.chat([Message(role="user", content="Reply with the single word pong.")], [])
    assert reply.content
    assert reply.tokens_in > 0


_STREAM_TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_rent",
        "description": "Look up a rent figure.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
}


@pytest.mark.skipif(os.environ.get("AGENT_LIVE_LLM") != "1", reason="manual live smoke; set AGENT_LIVE_LLM=1")
def test_live_stream_assembles_tools_usage_and_closes():
    """Opt-in check of the configured route. Skipped unless AGENT_LIVE_LLM=1."""
    from dotenv import load_dotenv

    from src.agent.app.config import load_agent_config

    load_dotenv()
    cfg = load_agent_config()
    if not cfg.api_key:
        pytest.skip("OPENROUTER_API_KEY is missing")
    llm = LiteLlm(model=cfg.model, api_key=cfg.api_key)
    messages = [
        Message(
            role="user",
            content="Call lookup_rent with query set to the single word rent. Do not answer in prose.",
        )
    ]
    specs = [_STREAM_TOOL]

    async def stream_once() -> list:
        agen = llm.astream(messages, specs)
        items: list = []
        try:
            async for item in agen:
                items.append(item)
        finally:
            await agen.aclose()
        return items

    items = asyncio.run(stream_once())
    reply = items[-1]
    assert isinstance(reply, LlmReply)
    assert reply.tool_calls
    assert reply.tool_calls[0].name == "lookup_rent"
    streamed_args = json.loads(reply.tool_calls[0].arguments)
    assert isinstance(streamed_args, dict)
    assert reply.tool_calls[0].id
    assert isinstance(reply.tokens_in, int) and reply.tokens_in > 0
    assert isinstance(reply.tokens_out, int) and reply.tokens_out > 0
    chat = asyncio.run(llm.achat(messages, specs))
    assert chat.tool_calls
    assert chat.tool_calls[0].name == reply.tool_calls[0].name
    assert json.loads(chat.tool_calls[0].arguments) == streamed_args


class _Function:
    def __init__(self, name: str, arguments: str) -> None:
        self.name = name
        self.arguments = arguments


class _ToolCall:
    def __init__(self, call_id: str, function: _Function) -> None:
        self.id = call_id
        self.function = function


class _Message:
    def __init__(self, content: str | None, tool_calls: list) -> None:
        self.content = content
        self.tool_calls = tool_calls


class _Choice:
    def __init__(self, message: _Message) -> None:
        self.message = message


class _Usage:
    def __init__(self, prompt_tokens: int, completion_tokens: int) -> None:
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens


class _Completion:
    def __init__(self, choices: list, usage: _Usage) -> None:
        self.choices = choices
        self.usage = usage
