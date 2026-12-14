"""OpenRouter chat via litellm. Public API: `LiteLlm`, `usd_cost`.

Does not import core. Tool-call arguments stay the raw string the provider sent.
`usd_cost` is USD for one call: token counts times the USD-per-million prices.
"""

import asyncio
import inspect
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import litellm

from src.agent.adapters.structured_log import log_provider_failure, record_provider_error
from src.agent.domain.types import LlmReply, Message, ToolCall

litellm.suppress_debug_info = True


class LlmUnavailable(Exception):
    """Primary and fallback models could not complete the request."""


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
        fallback_model: str | None = None,
        complete: Callable[..., Any] | None = None,
        acomplete: Callable[..., Any] | None = None,
        stream: Callable[..., Any] | None = None,
        timeout: float = 60,
    ) -> None:
        self._model = model
        self._fallback_model = (fallback_model or "").strip() or None
        self._api_key = api_key
        self._complete = complete or litellm.completion
        self._acomplete = acomplete or litellm.acompletion
        self._stream = stream
        self._timeout = timeout

    def chat(self, messages: list[Message], specs: list[dict[str, Any]]) -> LlmReply:
        """One completion. `specs` are OpenAI function specs. An empty list sends no tools."""
        return _reply(_sync_complete(self, messages, specs))

    async def achat(self, messages: list[Message], specs: list[dict[str, Any]]) -> LlmReply:
        """One async completion. Uses `acomplete`, not `complete`."""
        return _reply(await _async_complete(self, messages, specs))

    async def astream(
        self, messages: list[Message], specs: list[dict[str, Any]]
    ) -> AsyncIterator[str | LlmReply]:
        """Text deltas as they arrive, then one `LlmReply`.

        Tool fragments stay inside this method until that reply. A retryable
        error uses the chat fallback only before the first text delta. Cancelling
        the caller is not a provider failure.
        """
        last_exc: BaseException | None = None
        provider_errors = 0
        models = _models(self)
        for index, model in enumerate(models):
            source: Any = None
            yielded_text = False
            try:
                source = await _open_stream(self, model, messages, specs)
                turn = _StreamTurn()
                async for chunk in source:
                    text = turn.absorb(chunk)
                    if text:
                        yielded_text = True
                        yield text
                yield turn.finish()
                return
            except (asyncio.CancelledError, GeneratorExit):
                raise
            except BaseException as exc:
                last_exc = exc
                if _count_provider_error(exc):
                    provider_errors += 1
                if yielded_text or not _retryable_llm_error(exc) or index == len(models) - 1:
                    if provider_errors:
                        log_provider_failure(attempts=provider_errors)
                    _finish_llm_errors(last_exc)
            finally:
                absorbed = _pause_cancellation()
                try:
                    await _aclose(source)
                finally:
                    _resume_cancellation(absorbed)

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


def _provider_error_status(exc: BaseException) -> int | None:
    """429 or 5xx. Timeouts are retryable and are not provider errors."""
    code = getattr(exc, "status_code", None)
    if code is None:
        code = getattr(exc, "code", None)
    try:
        status = int(code)
    except (TypeError, ValueError):
        return None
    if status == 429 or status >= 500:
        return status
    return None


def _retryable_llm_error(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    return _provider_error_status(exc) is not None


def _count_provider_error(exc: BaseException) -> bool:
    if _provider_error_status(exc) is None:
        return False
    record_provider_error()
    return True


def _models(llm: LiteLlm) -> list[str]:
    models = [llm._model]
    if llm._fallback_model:
        models.append(llm._fallback_model)
    return models


def _finish_llm_errors(last_exc: BaseException | None) -> None:
    if last_exc is not None and _retryable_llm_error(last_exc):
        raise LlmUnavailable from last_exc
    if last_exc is not None:
        raise last_exc
    raise LlmUnavailable


def _sync_complete(llm: LiteLlm, messages: list[Message], specs: list[dict[str, Any]]) -> Any:
    last_exc: BaseException | None = None
    provider_errors = 0
    models = _models(llm)
    for index, model in enumerate(models):
        kwargs = llm._kwargs(messages, specs)
        kwargs["model"] = model
        try:
            return llm._complete(**kwargs)
        except BaseException as exc:
            last_exc = exc
            if _count_provider_error(exc):
                provider_errors += 1
            if not _retryable_llm_error(exc) or index == len(models) - 1:
                break
    if provider_errors:
        log_provider_failure(attempts=provider_errors)
    _finish_llm_errors(last_exc)


async def _async_complete(llm: LiteLlm, messages: list[Message], specs: list[dict[str, Any]]) -> Any:
    last_exc: BaseException | None = None
    provider_errors = 0
    models = _models(llm)
    for index, model in enumerate(models):
        kwargs = llm._kwargs(messages, specs)
        kwargs["model"] = model
        try:
            return await llm._acomplete(**kwargs)
        except BaseException as exc:
            last_exc = exc
            if _count_provider_error(exc):
                provider_errors += 1
            if not _retryable_llm_error(exc) or index == len(models) - 1:
                break
    if provider_errors:
        log_provider_failure(attempts=provider_errors)
    _finish_llm_errors(last_exc)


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


async def _open_stream(
    llm: LiteLlm, model: str, messages: list[Message], specs: list[dict[str, Any]]
) -> Any:
    kwargs = llm._kwargs(messages, specs)
    kwargs["model"] = model
    kwargs["stream"] = True
    kwargs["stream_options"] = {"include_usage": True}
    source = llm._stream(**kwargs) if llm._stream is not None else litellm.acompletion(**kwargs)
    if inspect.isawaitable(source):
        source = await source
    return source


async def _aclose(source: Any) -> None:
    if source is None:
        return
    close = getattr(source, "aclose", None)
    if close is None:
        close = getattr(source, "close", None)
    if close is None:
        return
    try:
        result = close()
        if inspect.isawaitable(result):
            await result
    except (asyncio.CancelledError, GeneratorExit):
        raise
    except Exception:
        return


def _pause_cancellation() -> int:
    task = asyncio.current_task()
    if task is None or not hasattr(task, "cancelling"):
        return 0
    absorbed = 0
    while task.cancelling():
        task.uncancel()
        absorbed += 1
    return absorbed


def _resume_cancellation(absorbed: int) -> None:
    if not absorbed:
        return
    task = asyncio.current_task()
    if task is None:
        return
    for _ in range(absorbed):
        task.cancel()


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


class _PartialTool:
    def __init__(self) -> None:
        self.call_id = ""
        self.name = ""
        self.arguments = ""


class _StreamTurn:
    """Private assembly of one streamed attempt. Not part of the port."""

    def __init__(self) -> None:
        self._parts: list[str] = []
        self._tools: dict[int, _PartialTool] = {}
        self.finish_reason: str | None = None
        self.tokens_in = 0
        self.tokens_out = 0
        self._prompt: int | None = None

    def absorb(self, chunk: Any) -> str:
        choices = _field(chunk, "choices") or []
        text = ""
        if choices:
            choice = choices[0]
            reason = _field(choice, "finish_reason")
            if reason:
                self.finish_reason = str(reason)
            delta = _field(choice, "delta")
            content = _field(delta, "content")
            if isinstance(content, str):
                text = content
            tool_calls = _field(delta, "tool_calls")
            if isinstance(tool_calls, (list, tuple)):
                for frag in tool_calls:
                    self._absorb_tool(frag)
        usage = _field(chunk, "usage")
        if usage is not None:
            prompt = int(_field(usage, "prompt_tokens", 0) or 0)
            completion = int(_field(usage, "completion_tokens", 0) or 0)
            self._note_usage(prompt, completion)
        if text:
            self._parts.append(text)
        return text

    def finish(self) -> LlmReply:
        content = "".join(self._parts)
        return LlmReply(
            content=content if content.strip() else None,
            tool_calls=self._calls(),
            tokens_in=self.tokens_in,
            tokens_out=self.tokens_out,
        )

    def _note_usage(self, prompt: int, completion: int) -> None:
        # A repeated prompt total is the provider's running snapshot, not a new bill.
        if prompt == 0 and completion == 0:
            return
        if self._prompt is not None and prompt == self._prompt:
            self.tokens_in = prompt
            self.tokens_out = completion
        else:
            self.tokens_in += prompt
            self.tokens_out += completion
        self._prompt = prompt

    def _absorb_tool(self, frag: Any) -> None:
        if frag is None or isinstance(frag, (str, bytes, int, float, bool)):
            return
        raw_index = _field(frag, "index", 0)
        if isinstance(raw_index, bool) or not isinstance(raw_index, int):
            return
        function = _field(frag, "function")
        name = _field(function, "name")
        arguments = _field(function, "arguments")
        raw_id = _field(frag, "id")
        if raw_id in (None, "") and name in (None, "") and arguments is None:
            return
        slot = self._tools.get(raw_index)
        if slot is None:
            slot = _PartialTool()
            self._tools[raw_index] = slot
        if raw_id not in (None, ""):
            text = str(raw_id)
            if text and not slot.call_id:
                slot.call_id = text
        if isinstance(name, str) and name:
            if not slot.name:
                slot.name = name
            elif not slot.name.endswith(name):
                slot.name += name
        if isinstance(arguments, str):
            slot.arguments += arguments
        elif arguments is not None:
            slot.arguments += json.dumps(arguments)

    def _calls(self) -> list[ToolCall]:
        if self.finish_reason == "length":
            return []
        ready: list[ToolCall] = []
        dropped = False
        for index in sorted(self._tools):
            call = _ready_call(self._tools[index])
            if call is None:
                dropped = True
                continue
            ready.append(call)
        if dropped and self.finish_reason not in ("stop", "tool_calls"):
            return []
        return ready


def _ready_call(slot: _PartialTool) -> ToolCall | None:
    if not slot.call_id or not slot.name:
        return None
    raw = slot.arguments
    if raw == "":
        return ToolCall(id=slot.call_id, name=slot.name, arguments="")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    return ToolCall(id=slot.call_id, name=slot.name, arguments=raw)
