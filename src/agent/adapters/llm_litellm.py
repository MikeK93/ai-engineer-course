"""OpenRouter chat via litellm. Public API: `LiteLlm`, `usd_cost`.

Does not import core. Tool-call arguments stay the raw string the provider sent.
`usd_cost` is USD for one call: token counts times the USD-per-million prices.
"""

import inspect
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import litellm

from src.agent.domain.types import LlmReply, Message, ToolCall

litellm.suppress_debug_info = True


def usd_cost(tokens_in: int, tokens_out: int, price_in: float, price_out: float) -> float:
    """USD for these token counts. Prices are USD per million tokens."""
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


class LiteLlm:
    """One model. `complete` is litellm.completion; `acomplete` is litellm.acompletion."""

    def __init__(
        self,
        model: str,
        *,
        api_key: str | None = None,
        complete: Callable[..., Any] | None = None,
        acomplete: Callable[..., Any] | None = None,
        stream: Callable[..., Any] | None = None,
        timeout: float = 60,
    ) -> None:
        self._model = model
        self._api_key = api_key
        self._complete = complete or litellm.completion
        self._acomplete = acomplete or litellm.acompletion
        self._stream = stream
        self._timeout = timeout

    def chat(self, messages: list[Message], specs: list[dict[str, Any]]) -> LlmReply:
        """One completion. `specs` are OpenAI function specs. An empty list sends no tools."""
        return _reply(self._complete(**self._kwargs(messages, specs)))

    async def achat(self, messages: list[Message], specs: list[dict[str, Any]]) -> LlmReply:
        """One async completion. Uses `acomplete`, not `complete`."""
        return _reply(await self._acomplete(**self._kwargs(messages, specs)))

    async def astream(
        self, messages: list[Message], specs: list[dict[str, Any]]
    ) -> AsyncIterator[str | LlmReply]:
        """Content deltas, then one `LlmReply` whose tokens are the sum of the chunks."""
        kwargs = self._kwargs(messages, specs)
        kwargs["stream"] = True
        source = self._stream(**kwargs) if self._stream is not None else litellm.acompletion(**kwargs)
        if inspect.isawaitable(source):
            source = await source
        parts: list[str] = []
        tokens_in = 0
        tokens_out = 0
        async for chunk in source:
            text, got_in, got_out = _stream_delta(chunk)
            tokens_in += got_in
            tokens_out += got_out
            if text:
                parts.append(text)
                yield text
        content = "".join(parts)
        yield LlmReply(
            content=content if content.strip() else None,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )

    def _kwargs(self, messages: list[Message], specs: list[dict[str, Any]]) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": [_message(item) for item in messages],
            "temperature": 0,
            "timeout": self._timeout,
            "num_retries": 0,
        }
        if self._api_key:
            kwargs["api_key"] = self._api_key
        if specs:
            kwargs["tools"] = specs
            kwargs["tool_choice"] = "auto"
        return kwargs


def _message(item: Message) -> dict[str, Any]:
    if item.role == "tool":
        return {"role": "tool", "tool_call_id": item.tool_call_id, "content": item.content}
    payload: dict[str, Any] = {"role": item.role, "content": item.content}
    if item.tool_calls:
        payload["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in item.tool_calls
        ]
        if not item.content:
            payload["content"] = None
    return payload


def _reply(resp: Any) -> LlmReply:
    message = resp.choices[0].message
    usage = getattr(resp, "usage", None)
    content = getattr(message, "content", None)
    if isinstance(content, str) and not content.strip():
        content = None
    return LlmReply(
        content=content,
        tool_calls=_tool_calls(message),
        tokens_in=int(getattr(usage, "prompt_tokens", 0) or 0),
        tokens_out=int(getattr(usage, "completion_tokens", 0) or 0),
    )


def _stream_delta(chunk: Any) -> tuple[str, int, int]:
    choices = getattr(chunk, "choices", None) or []
    text = ""
    if choices:
        delta = getattr(choices[0], "delta", None)
        content = getattr(delta, "content", None) if delta is not None else None
        if isinstance(content, str):
            text = content
    usage = getattr(chunk, "usage", None)
    tokens_in = int(getattr(usage, "prompt_tokens", 0) or 0)
    tokens_out = int(getattr(usage, "completion_tokens", 0) or 0)
    return text, tokens_in, tokens_out


def _tool_calls(message: Any) -> list[ToolCall]:
    raw = getattr(message, "tool_calls", None) or []
    calls: list[ToolCall] = []
    for item in raw:
        function = item.function
        arguments = function.arguments
        if arguments is None:
            arguments = ""
        elif not isinstance(arguments, str):
            arguments = json.dumps(arguments)
        calls.append(ToolCall(id=str(item.id), name=str(function.name), arguments=arguments))
    return calls
